#!/bin/sh
# Generate a short-lived demo CA and a server certificate in PRIVATE_DIR, and
# publish only the CA certificate in TRUST_DIR (ADR-0002).
# Usage: make-certs PRIVATE_DIR TRUST_DIR SERVER_NAME
set -eu
umask 077

private=$1
trust=$2
name=$3

mkdir -p "$private" "$trust"
cd "$private"

cat > ca.cnf <<'CNF'
[req]
distinguished_name = dn
x509_extensions = ca
[dn]
[ca]
basicConstraints = critical, CA:TRUE
keyUsage = critical, keyCertSign
subjectKeyIdentifier = hash
CNF
cat > server.ext <<CNF
basicConstraints = critical, CA:FALSE
keyUsage = critical, digitalSignature
extendedKeyUsage = serverAuth
subjectAltName = DNS:$name
authorityKeyIdentifier = keyid
CNF

openssl req -config ca.cnf -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -noenc \
    -keyout ca.key -out ca.crt -days 7 -subj '/CN=PQC-Gateway demo CA'
openssl req -config ca.cnf -new -newkey ec -pkeyopt ec_paramgen_curve:P-256 -noenc \
    -keyout server.key -out server.csr -subj "/CN=$name"
openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -extfile server.ext \
    -days 7 -out server.crt
rm ca.key server.csr

# Publish atomically so a reader never sees a partial certificate.
cp ca.crt "$trust/ca.crt.tmp"
chmod 644 "$trust/ca.crt.tmp"
mv "$trust/ca.crt.tmp" "$trust/ca.crt"
