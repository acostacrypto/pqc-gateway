#!/bin/sh
# Generate a short-lived demo CA and server certificate, publish only the CA
# certificate and run the lab's TLS 1.3 server (ADR-0002, ADR-0003).
set -eu
umask 077

private=/run/pqc-server
trust=/run/pqc-trust
groups=x25519:X25519MLKEM768:x25519_bikel1:x25519_hqc1
groups=$groups:x448:x448_mlkem768:x448_bikel3:x448_hqc3
groups=$groups:secp384r1:p384_mlkem768:p384_bikel3:p384_hqc3
groups=$groups:secp521r1:p521_mlkem1024:p521_bikel5:p521_hqc5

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
cat > server.ext <<'CNF'
basicConstraints = critical, CA:FALSE
keyUsage = critical, digitalSignature
extendedKeyUsage = serverAuth
subjectAltName = DNS:gateway
authorityKeyIdentifier = keyid
CNF

openssl req -config ca.cnf -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -noenc \
    -keyout ca.key -out ca.crt -days 7 -subj '/CN=PQC-Gateway demo CA'
openssl req -config ca.cnf -new -newkey ec -pkeyopt ec_paramgen_curve:P-256 -noenc \
    -keyout server.key -out server.csr -subj '/CN=gateway'
openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -extfile server.ext \
    -days 7 -out server.crt
rm ca.key server.csr

# Publish atomically so a reader never sees a partial certificate.
cp ca.crt "$trust/ca.crt.tmp"
chmod 644 "$trust/ca.crt.tmp"
mv "$trust/ca.crt.tmp" "$trust/ca.crt"

exec openssl s_server -accept 4433 -tls1_3 -num_tickets 0 \
    -cert server.crt -key server.key -groups "$groups" -www
