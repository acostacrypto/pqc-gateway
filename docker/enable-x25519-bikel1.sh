#!/bin/sh
# Enable the x25519_bikel1 TLS group, which oqs-provider ships disabled
# (ADR-0003). Changes the minimum TLS and DTLS versions of code point 65042.
set -eu

file=$1
disabled='{65042, 128, -1, 0, -1, 0, 1},'
enabled='{65042, 128, TLS1_3_VERSION, 0, DTLS1_3_VERSION, 0, 1},'

matches=$(grep -cF -- "$disabled" "$file" || true)
if [ "$matches" != 1 ]; then
    printf '%s\n' "Expected one disabled x25519_bikel1 entry in $file, found $matches" >&2
    exit 1
fi
sed -i "s/$disabled/$enabled/" "$file"
