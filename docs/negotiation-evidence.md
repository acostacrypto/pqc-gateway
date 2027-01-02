# Negotiation evidence

Example output of the lab, and how to read it. It was captured on 2027-01-02
with OpenSSL 3.5.10 and `oqs-provider` 0.12.0, from the `docker/` and `src/` of
revision `ca1c5dd`. The build had one local change: the base image also trusted
the certificate of the network proxy of the build machine. The output holds no
keys. Container addresses and OpenSSL's error codes will differ on your machine.

The commands run in the client container. Start the lab first, as the
[README](../README.md#run-the-tls-lab) says, and prefix each command with:

```text
docker compose -f docker/docker-compose.yml exec client python3 -m pqc_gateway.cli
```

An `OK` line means four things were checked: TLS 1.3, the certificate chain
against the demo CA, the server name, and that the negotiated group is one that
was expected. A `FAIL` line lists what was not met and exits with status 1.

## Accepted connections

`check`: the default group.

```text
OK TLS 1.3, certificate and name tls-lab verified, group X25519MLKEM768
```

`check --group x25519_hqc1`: a group from `oqs-provider`.

```text
OK TLS 1.3, certificate and name tls-lab verified, group x25519_hqc1
```

`check --profile compatible --offer x25519:X25519MLKEM768`: the client prefers
the classical group, and the server still picks the hybrid.

```text
OK TLS 1.3, certificate and name tls-lab verified, group X25519MLKEM768 (hybrid), allowed by profile compatible
```

`check --profile compatible --group x25519`: a classical client. The
compatibility profile accepts it, and the line says `classical`.

```text
OK TLS 1.3, certificate and name tls-lab verified, group x25519 (classical), allowed by profile compatible
```

`request --profile strict-standard`: through the gateway. The backend reports
the group that the gateway told it.

```text
OK TLS 1.3, certificate and name gateway verified, group X25519MLKEM768 (hybrid), allowed by profile strict-standard
backend: {"service": "pqc-gateway synthetic backend", "tls_group": "X25519MLKEM768", "tls_group_kind": "hybrid"}
```

## Rejected connections

These failures are the expected result.

`check --profile strict-standard --group x25519`: a classical client and a
hybrid-only profile. The server sends a `handshake failure` alert.

```text
FAIL x25519: s_client exited with status 1; TLS 1.3 was not negotiated; the server name tls-lab was not verified; no negotiated group was reported; profile strict-standard allows none of the offered groups
Connecting to 172.18.0.2
804B7743167F0000:error:0A000410:SSL routines:ssl3_read_bytes:ssl/tls alert handshake failure:ssl/record/rec_layer_s3.c:918:SSL alert number 40
```

`check --server-name wrong.example`: the certificate is for another name.

```text
FAIL X25519MLKEM768: s_client exited with status 1; the certificate was not verified; the server name wrong.example was not verified
Connecting to 172.18.0.2
depth=0 CN=tls-lab
verify error:num=62:hostname mismatch
808B20C2EA7F0000:error:0A000086:SSL routines:tls_post_process_server_certificate:certificate verify failed:ssl/statem/statem_clnt.c:2124:
```

`check --cafile /run/pqc-gateway-trust/ca.crt`: the CA of the gateway does not
vouch for the lab server.

```text
FAIL X25519MLKEM768: s_client exited with status 1; the certificate was not verified; the server name tls-lab was not verified
Connecting to 172.18.0.2
depth=0 CN=tls-lab
verify error:num=20:unable to get local issuer certificate
804BCC97B37F0000:error:0A000086:SSL routines:tls_post_process_server_certificate:certificate verify failed:ssl/statem/statem_clnt.c:2124:
```

## What OpenSSL reports

The check reads these lines of `openssl s_client`, shown here for
`X25519MLKEM768` against port 4433:

```text
Peer signature type: ecdsa_secp256r1_sha256
Negotiated TLS1.3 group: X25519MLKEM768
SSL handshake has read 1947 bytes and written 1575 bytes
Verification: OK
Verified peername: tls-lab
New, TLSv1.3, Cipher is TLS_AES_256_GCM_SHA384
```

- The group line is the evidence of the key exchange. For `x25519`, `x448` and
  the NIST curves, OpenSSL writes `Peer Temp Key` instead.
- The signature is ECDSA: authentication is classical in every case.
- These byte totals are not the figures of the benchmark, which
  [count a different interval](methodology.md#required-measurements).

## What this does not show

A listed group is not a negotiated one:
`openssl list -tls-groups` only says what a build can offer. The output above
shows one connection each, not performance, and not that the implementations
are secure.
