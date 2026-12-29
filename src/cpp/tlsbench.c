/*
 * One TLS 1.3 handshake per attempt, measured on both endpoints
 * (docs/methodology.md). All TLS and cryptography come from libssl.
 *
 *   tlsbench server --port P --cert FILE --key FILE --groups LIST
 *   tlsbench client --host H --port P --server-name N --cafile FILE --group G
 *   tlsbench worker --host H --port P --server-name N --cafile FILE
 *
 * The client makes one attempt. The worker is one long-lived client process: it
 * reads a group name per line and makes one attempt for each, so that first-use
 * initialisation is paid during warm-up. Both print one JSON object per attempt.
 * The server handles one
 * connection at a time, so that thread CPU time belongs to that handshake.
 */
#define _POSIX_C_SOURCE 200809L

#include <errno.h>
#include <netdb.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>

#include <openssl/err.h>
#include <openssl/ssl.h>

#define CIPHERSUITE "TLS_AES_256_GCM_SHA384"
#define TIMEOUT_SECONDS 10

struct options {
    const char *host, *port, *cert, *key, *cafile, *server_name, *groups;
};

static double now_ms(clockid_t clock)
{
    struct timespec t;

    if (clock_gettime(clock, &t) != 0) {
        perror("clock_gettime");
        exit(2);
    }
    return (double)t.tv_sec * 1e3 + (double)t.tv_nsec / 1e6;
}

static void set_timeouts(int fd)
{
    struct timeval limit = { .tv_sec = TIMEOUT_SECONDS };

    setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &limit, sizeof(limit));
    setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &limit, sizeof(limit));
}

/* Full handshakes only: no tickets, no session cache, no read-ahead. */
static SSL_CTX *new_context(const SSL_METHOD *method, const char *groups)
{
    SSL_CTX *ctx = SSL_CTX_new(method);

    if (ctx == NULL
        || !SSL_CTX_set_min_proto_version(ctx, TLS1_3_VERSION)
        || !SSL_CTX_set_max_proto_version(ctx, TLS1_3_VERSION)
        || !SSL_CTX_set_ciphersuites(ctx, CIPHERSUITE)
        || !SSL_CTX_set1_groups_list(ctx, groups)
        || !SSL_CTX_set_num_tickets(ctx, 0)) {
        ERR_print_errors_fp(stderr);
        exit(2);
    }
    SSL_CTX_set_session_cache_mode(ctx, SSL_SESS_CACHE_OFF);
    SSL_CTX_set_read_ahead(ctx, 0);
    return ctx;
}

static int serve(const struct options *o)
{
    SSL_CTX *ctx = new_context(TLS_server_method(), o->groups);
    struct addrinfo hints = { .ai_family = AF_INET, .ai_socktype = SOCK_STREAM,
                              .ai_flags = AI_PASSIVE };
    struct addrinfo *address;
    int listener, on = 1;

    if (SSL_CTX_use_certificate_chain_file(ctx, o->cert) != 1
        || SSL_CTX_use_PrivateKey_file(ctx, o->key, SSL_FILETYPE_PEM) != 1) {
        ERR_print_errors_fp(stderr);
        return 2;
    }
    if (getaddrinfo(NULL, o->port, &hints, &address) != 0) {
        fprintf(stderr, "invalid port %s\n", o->port);
        return 2;
    }
    listener = socket(address->ai_family, address->ai_socktype, 0);
    if (listener < 0
        || setsockopt(listener, SOL_SOCKET, SO_REUSEADDR, &on, sizeof(on)) != 0
        || bind(listener, address->ai_addr, address->ai_addrlen) != 0
        || listen(listener, 16) != 0) {
        perror("listen");
        return 2;
    }
    freeaddrinfo(address);

    for (;;) {
        int fd = accept(listener, NULL, NULL);
        SSL *ssl;
        double cpu;
        char report[128], rest[16];
        int length, accepted;

        if (fd < 0) {
            if (errno == EINTR || errno == ECONNABORTED)
                continue;
            perror("accept");
            return 2;
        }
        set_timeouts(fd);
        ERR_clear_error();
        ssl = SSL_new(ctx);
        if (ssl == NULL || !SSL_set_fd(ssl, fd)) {
            ERR_print_errors_fp(stderr);
            return 2;
        }

        cpu = now_ms(CLOCK_THREAD_CPUTIME_ID);
        accepted = SSL_accept(ssl);
        cpu = now_ms(CLOCK_THREAD_CPUTIME_ID) - cpu;

        if (accepted == 1) {
            /* Sent after, and outside, the measured interval. */
            length = snprintf(report, sizeof(report), "%.6f %llu %llu\n", cpu,
                              (unsigned long long)BIO_number_read(SSL_get_rbio(ssl)),
                              (unsigned long long)BIO_number_written(SSL_get_wbio(ssl)));
            if (SSL_write(ssl, report, length) == length) {
                SSL_shutdown(ssl);
                /* Wait for the client's close so that no data is reset. */
                SSL_read(ssl, rest, sizeof(rest));
            }
        } else {
            ERR_print_errors_fp(stderr);
        }
        SSL_free(ssl);
        close(fd);
    }
}

static int connect_tcp(const char *host, const char *port)
{
    struct addrinfo hints = { .ai_family = AF_UNSPEC, .ai_socktype = SOCK_STREAM };
    struct addrinfo *list, *a;
    int fd = -1;

    if (getaddrinfo(host, port, &hints, &list) != 0)
        return -1;
    for (a = list; a != NULL; a = a->ai_next) {
        fd = socket(a->ai_family, a->ai_socktype, a->ai_protocol);
        if (fd < 0)
            continue;
        set_timeouts(fd);
        if (connect(fd, a->ai_addr, a->ai_addrlen) == 0)
            break;
        close(fd);
        fd = -1;
    }
    freeaddrinfo(list);
    return fd;
}

/* Two ClientHello messages mean the server sent a HelloRetryRequest. */
static void count_client_hello(int write_p, int version, int content_type,
                               const void *buf, size_t len, SSL *ssl, void *arg)
{
    (void)version;
    (void)ssl;
    if (write_p && content_type == SSL3_RT_HANDSHAKE && len > 0
        && ((const unsigned char *)buf)[0] == SSL3_MT_CLIENT_HELLO)
        ++*(int *)arg;
}

static void print_string(const char *name, const char *value)
{
    printf("\"%s\":", name);
    if (value == NULL) {
        printf("null");
        return;
    }
    putchar('"');
    for (; *value != '\0'; value++)
        if (*value != '"' && *value != '\\' && (unsigned char)*value >= 0x20)
            putchar(*value);
    putchar('"');
}

static void print_number(const char *name, int present, double value, int decimals)
{
    if (present)
        printf(",\"%s\":%.*f", name, decimals, value);
    else
        printf(",\"%s\":null", name);
}

static SSL_CTX *client_context(const struct options *o)
{
    SSL_CTX *ctx = new_context(TLS_client_method(), "x25519");

    SSL_CTX_set_verify(ctx, SSL_VERIFY_PEER, NULL);
    /* Only the lab CA is trusted; default system paths are not loaded. */
    if (SSL_CTX_load_verify_file(ctx, o->cafile) != 1) {
        ERR_print_errors_fp(stderr);
        exit(2);
    }
    return ctx;
}

/* One connection offering exactly one group; prints its JSON line. */
static int attempt(SSL_CTX *ctx, const struct options *o, const char *group)
{
    SSL *ssl = NULL;
    const char *negotiated = NULL, *failure = NULL, *issue = NULL;
    double elapsed = 0, client_cpu = 0, server_cpu = 0;
    unsigned long long sent = 0, received = 0, server_read = 0, server_written = 0;
    int fd, hellos = 0, connected = 0, reported = 0;

    fd = connect_tcp(o->host, o->port);
    if (fd < 0) {
        failure = "TCP connection failed";
    } else {
        ssl = SSL_new(ctx);
        if (ssl == NULL || !SSL_set_fd(ssl, fd) || !SSL_set1_host(ssl, o->server_name)
            || !SSL_set_tlsext_host_name(ssl, o->server_name)) {
            ERR_print_errors_fp(stderr);
            return 2;
        }
        if (!SSL_set1_groups_list(ssl, group))
            failure = "group not available";
        SSL_set_msg_callback(ssl, count_client_hello);
        SSL_set_msg_callback_arg(ssl, &hellos);
        ERR_clear_error();

        double wall = now_ms(CLOCK_MONOTONIC);
        double cpu = now_ms(CLOCK_THREAD_CPUTIME_ID);
        int result = failure == NULL ? SSL_connect(ssl) : 0;
        client_cpu = now_ms(CLOCK_THREAD_CPUTIME_ID) - cpu;
        elapsed = now_ms(CLOCK_MONOTONIC) - wall;

        if (failure != NULL) {
            /* Nothing was sent. */
        } else if (result != 1) {
            unsigned long error = ERR_peek_error();
            long verify = SSL_get_verify_result(ssl);

            if (verify != X509_V_OK)
                failure = X509_verify_cert_error_string(verify);
            else if (error != 0)
                failure = ERR_reason_error_string(error);
            if (failure == NULL)
                failure = "handshake failed or timed out";
        } else {
            char report[128] = { 0 };
            int length;

            connected = 1;
            sent = BIO_number_written(SSL_get_wbio(ssl));
            received = BIO_number_read(SSL_get_rbio(ssl));
            negotiated = SSL_group_to_name(ssl, SSL_get_negotiated_group(ssl));

            length = SSL_read(ssl, report, sizeof(report) - 1);
            reported = length > 0
                && sscanf(report, "%lf %llu %llu", &server_cpu,
                          &server_read, &server_written) == 3;
            if (!reported)
                issue = "no server report";
            else if (server_read != sent || server_written != received)
                issue = "byte counts differ between endpoints";
            SSL_shutdown(ssl);
            /* Read the server's close_notify: unread data would reset TCP. */
            SSL_read(ssl, report, sizeof(report));

            if (negotiated == NULL || strcasecmp(negotiated, group) != 0)
                failure = "unexpected group";
        }
    }

    putchar('{');
    print_string("group_offered", group);
    putchar(',');
    print_string("group_negotiated", negotiated);
    printf(",\"success\":%s,", failure == NULL ? "true" : "false");
    print_string("failure_reason", failure);
    printf(",\"hello_retry_request\":%s", hellos > 1 ? "true" : "false");
    print_number("handshake_ms", connected, elapsed, 6);
    print_number("client_cpu_ms", connected, client_cpu, 6);
    print_number("server_cpu_ms", reported, server_cpu, 6);
    print_number("cpu_total_ms", reported, client_cpu + server_cpu, 6);
    print_number("bytes_client_to_server", connected, (double)sent, 0);
    print_number("bytes_server_to_client", connected, (double)received, 0);
    print_number("bytes_total", connected, (double)(sent + received), 0);
    putchar(',');
    print_string("measurement_issue", issue);
    puts("}");

    fflush(stdout);
    SSL_free(ssl);
    if (fd >= 0)
        close(fd);
    return failure == NULL ? 0 : 1;
}

static int client(const struct options *o)
{
    SSL_CTX *ctx = client_context(o);
    int status = attempt(ctx, o, o->groups);

    SSL_CTX_free(ctx);
    return status;
}

static int work(const struct options *o)
{
    SSL_CTX *ctx = client_context(o);
    char group[128];

    while (fgets(group, sizeof(group), stdin) != NULL) {
        group[strcspn(group, "\r\n")] = '\0';
        if (group[0] != '\0' && attempt(ctx, o, group) == 2)
            return 2;
    }
    SSL_CTX_free(ctx);
    return 0;
}

static int usage(void)
{
    fputs("usage: tlsbench server --port P --cert FILE --key FILE --groups LIST\n"
          "       tlsbench client --host H --port P --server-name N --cafile FILE"
          " --group G\n"
          "       tlsbench worker --host H --port P --server-name N --cafile FILE\n",
          stderr);
    return 2;
}

int main(int argc, char **argv)
{
    struct options o = { 0 };
    int i, is_server, is_worker;

    if (argc < 2)
        return usage();
    is_server = strcmp(argv[1], "server") == 0;
    is_worker = strcmp(argv[1], "worker") == 0;
    if (!is_server && !is_worker && strcmp(argv[1], "client") != 0)
        return usage();

    for (i = 2; i + 1 < argc; i += 2) {
        const char *name = argv[i], *value = argv[i + 1];

        if (strcmp(name, "--port") == 0)
            o.port = value;
        else if (is_server && strcmp(name, "--cert") == 0)
            o.cert = value;
        else if (is_server && strcmp(name, "--key") == 0)
            o.key = value;
        else if (is_server && strcmp(name, "--groups") == 0)
            o.groups = value;
        else if (!is_server && strcmp(name, "--host") == 0)
            o.host = value;
        else if (!is_server && strcmp(name, "--server-name") == 0)
            o.server_name = value;
        else if (!is_server && strcmp(name, "--cafile") == 0)
            o.cafile = value;
        else if (!is_server && !is_worker && strcmp(name, "--group") == 0)
            o.groups = value;
        else
            return usage();
    }
    if (i != argc || o.port == NULL || (!is_worker && o.groups == NULL)
        || (is_server && (o.cert == NULL || o.key == NULL))
        || (!is_server && (o.host == NULL || o.server_name == NULL || o.cafile == NULL)))
        return usage();

    /* A closed peer must fail the write, not end the process. */
    signal(SIGPIPE, SIG_IGN);
    if (is_server)
        return serve(&o);
    return is_worker ? work(&o) : client(&o);
}
