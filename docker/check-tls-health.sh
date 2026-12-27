#!/bin/sh
# Healthy means a verified TLS 1.3 handshake with the hybrid reference group on
# both listeners.
for port in 4433 4434; do
    openssl s_client -connect "localhost:$port" -servername gateway \
        -verify_hostname gateway -verify_return_error \
        -CAfile /run/pqc-trust/ca.crt -no-CApath -no-CAstore \
        -tls1_3 -groups X25519MLKEM768 </dev/null >/dev/null 2>&1 || exit 1
done
