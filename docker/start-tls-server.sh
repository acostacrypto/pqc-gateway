#!/bin/sh
# Generate a short-lived demo CA and server certificate, publish only the CA
# certificate and run the lab's TLS 1.3 server (ADR-0002, ADR-0003).
set -eu
umask 077

private=/run/pqc-server
trust=/run/pqc-trust
classical=x25519:x448:secp384r1:secp521r1
hybrid=X25519MLKEM768:x25519_bikel1:x25519_hqc1
hybrid=$hybrid:x448_mlkem768:x448_bikel3:x448_hqc3
hybrid=$hybrid:p384_mlkem768:p384_bikel3:p384_hqc3
hybrid=$hybrid:p521_mlkem1024:p521_bikel5:p521_hqc5

sh /usr/local/bin/make-certs "$private" "$trust" tls-lab
cd "$private"

serve() {
    exec openssl s_server -accept "$1" -tls1_3 -num_tickets 0 \
        -cert server.crt -key server.key -groups "$2" -www
}

# One listener per policy profile (ADR-0004). 4433 accepts the 16 compared
# groups and 4435 is the measurement server, which handles one connection at a
# time; neither applies a policy.
tlsbench server --port 4435 --cert server.crt --key server.key \
    --groups "$classical:$hybrid" &
while read -r name port groups; do
    case $name in '' | '#'*) continue ;; esac
    serve "$port" "$groups" </dev/null &
done < /usr/local/share/pqc-gateway/tls-profiles.conf
serve 4433 "$classical:$hybrid"
