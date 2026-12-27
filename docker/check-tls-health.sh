#!/bin/sh
# Healthy means a verified TLS 1.3 handshake with the hybrid reference group.
exec openssl s_client -connect localhost:4433 -servername gateway \
    -verify_hostname gateway -verify_return_error \
    -CAfile /run/pqc-trust/ca.crt -no-CApath -no-CAstore \
    -tls1_3 -groups X25519MLKEM768 </dev/null >/dev/null 2>&1
