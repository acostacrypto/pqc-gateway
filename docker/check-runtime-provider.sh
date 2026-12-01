#!/bin/sh

providers=$(openssl list -providers) || exit "$?"
printf '%s\n' "$providers"

if ! printf '%s\n' "$providers" | grep -qxE '[[:blank:]]+oqsprovider[[:blank:]]*'; then
    echo 'Expected oqsprovider to be loaded by the runtime OpenSSL configuration' >&2
    exit 1
fi
