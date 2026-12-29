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
