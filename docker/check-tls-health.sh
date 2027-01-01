#!/bin/sh
# Ready after one verified TLS 1.3 handshake with the hybrid reference group on
# the s_server listeners. From then on only check that the ports listen:
# repeated handshakes would take CPU time away from a benchmark run.
ready=/run/pqc-server/ready

profiles=/usr/local/share/pqc-gateway/tls-profiles.conf

for port in 4433 4435 $(awk '!/^#/ && NF { print $2 }' "$profiles"); do
    grep -qE ":$(printf '%04X' "$port") [0-9A-F]+:0000 0A " /proc/net/tcp /proc/net/tcp6 || exit 1
done
[ -e "$ready" ] && exit 0

for port in 4433 4434; do
    openssl s_client -connect "localhost:$port" -servername tls-lab \
        -verify_hostname tls-lab -verify_return_error \
        -CAfile /run/pqc-trust/ca.crt -no-CApath -no-CAstore \
        -tls1_3 -groups X25519MLKEM768 </dev/null >/dev/null 2>&1 || exit 1
done
touch "$ready"
