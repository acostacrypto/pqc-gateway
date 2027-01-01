#!/bin/sh
# The gateway: nginx terminates TLS 1.3 with one policy profile (PQC_PROFILE,
# ADR-0004) and forwards HTTP to the synthetic backend (ADR-0005).
set -eu
umask 077

private=/run/pqc-server
profile=${PQC_PROFILE:-strict-standard}
groups=$(awk -v name="$profile" '$1 == name { print $3 }' \
    /usr/local/share/pqc-gateway/tls-profiles.conf)
if [ -z "$groups" ]; then
    echo "start-proxy: unknown profile: $profile" >&2
    exit 1
fi

rm -f "$private/ready"
sh /usr/local/bin/make-certs "$private" /run/pqc-trust gateway

cat > "$private/nginx.conf" <<CONF
daemon off;
worker_processes 1;
pid $private/nginx.pid;
error_log /dev/stderr warn;
events {}
http {
    # Writable by the unprivileged user.
    client_body_temp_path $private/client_body;
    proxy_temp_path $private/proxy;
    fastcgi_temp_path $private/fastcgi;
    uwsgi_temp_path $private/uwsgi;
    scgi_temp_path $private/scgi;
    server_tokens off;
    log_format tls '\$remote_addr "\$request" \$status profile=$profile group=\$ssl_curve';
    access_log /dev/stdout tls;
    # Ask Docker's DNS again, so that a backend that comes back with another
    # address is found (ADR-0005).
    resolver 127.0.0.11 valid=5s;
    upstream synthetic {
        zone synthetic 64k;
        server backend:8080 resolve;
    }
    server {
        listen 8443 ssl;
        server_name gateway;
        ssl_certificate $private/server.crt;
        ssl_certificate_key $private/server.key;
        ssl_protocols TLSv1.3;
        ssl_ecdh_curve $groups;
        # Every connection does a full handshake.
        ssl_session_tickets off;
        ssl_session_cache off;
        location / {
            proxy_pass http://synthetic;
            proxy_connect_timeout 2s;
            # Set here, so a client cannot supply its own.
            proxy_set_header X-TLS-Group \$ssl_curve;
        }
    }
}
CONF

echo "start-proxy: profile $profile"
exec /opt/ossl/nginx/sbin/nginx -e /dev/stderr -c "$private/nginx.conf"
