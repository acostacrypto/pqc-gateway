#!/bin/sh
# Ready after one verified TLS 1.3 handshake with the profile's first group.
# From then on only check the port, so as not to disturb a benchmark run.
ready=/run/pqc-server/ready

grep -qE ":$(printf '%04X' 8443) [0-9A-F]+:0000 0A " /proc/net/tcp /proc/net/tcp6 || exit 1
[ -e "$ready" ] && exit 0

group=$(awk -v name="${PQC_PROFILE:-strict-standard}" \
    '$1 == name { split($3, first, /[:\/]/); print first[1] }' \
    /usr/local/share/pqc-gateway/tls-profiles.conf)
openssl s_client -connect localhost:8443 -servername gateway \
    -verify_hostname gateway -verify_return_error \
    -CAfile /run/pqc-trust/ca.crt -no-CApath -no-CAstore \
    -tls1_3 -groups "$group" </dev/null >/dev/null 2>&1 || exit 1
touch "$ready"
