# ADR-0002: start with a reproducible TLS lab

- **Status:** Accepted; the reference route and group selection are superseded
  by [ADR-0003](ADR-0003-comparison-groups-and-measurement.md)
- **Date:** 2026-12-01
- **Updates:** [ADR-0001](ADR-0001-liboqs-oqs-provider.md)

## Context

The first deliverable is a reproducible TLS 1.3 lab, followed by a minimal
gateway that terminates TLS and proxies to a synthetic HTTP backend. The
lab must expose what actually negotiates and support comparisons between
groups under the same controls.

[OpenSSL 3.5 LTS](https://openssl-library.org/news/openssl-3.5-notes/)
supports `X25519MLKEM768` in its default provider. The group is specified in
[RFC 10024](https://www.rfc-editor.org/info/rfc10024/).
[`oqs-provider`](https://github.com/open-quantum-safe/oqs-provider/blob/0.12.0/README.md#using-with-openssl--35)
does not expose its duplicate implementation when an exact algorithm is
already available from OpenSSL's default provider. Loading both providers or
listing a group does not establish that the handshake used OQS.

## Decision

1. **Use native OpenSSL as the reference path.** Use a pinned, maintained
   OpenSSL 3.5 patch and its default provider for the controlled comparison of
   `X25519` and `X25519MLKEM768`. Pin the release tarball's published SHA-256
   and check it before extraction. Record the build and provider configuration.
2. **Keep OQS as an experimental path.** Retain `liboqs` and `oqs-provider`
   to investigate additional algorithms, including HQC and Classic McEliece.
   For each candidate, verify version compatibility, KEM availability in
   `liboqs`, its exposure as a TLS group by the provider, and successful
   negotiation. KEM availability alone does not imply TLS support. The exact
   group list, including any pure PQC comparison condition, will be decided
   in a dedicated design session. Build from the
   [pinned OQS sources](../architecture.md#oqs-source-pins) and record their
   exact commits with any reference results from this path.
3. **Separate the negotiation policies.** Plan for several hybrid-only
   profiles and an explicitly selected compatibility profile that also
   permits documented classical negotiation. Define the offered and accepted
   groups, their order and expected outcomes for each profile in the group
   design session. Record the group selected on each connection.
4. **Configure trust automatically for the lab client.** Keep server
   authentication constant across profiles. Generate short-lived material
   locally at startup and provide the trusted demo CA or server certificate
   to the client through the lab setup. The client uses that public trust
   material by default and still verifies the certificate and expected server
   name. The server private key stays with the server. The host trust store
   is outside this setup.

## Consequences

- The lab can establish a classical and a hybrid reference before OQS group
  selection. An OQS profile may provide coverage for some candidates only;
  document unsupported TLS candidates and the exact stack that was checked.
- The compatibility profile demonstrates a deliberate policy choice. A
  classical result there is reported as such; the same result under a
  hybrid-only profile fails the policy check.
- The gateway reuses the lab's validated TLS policy and trust setup. Backend
  behavior and gateway performance are distinct from the reference handshake
  benchmark.
- Both gateway stages default to the official Ubuntu 24.04 OCI index pinned
  in `docker/Dockerfile.gateway`. This fixes the starting image while Docker
  selects the platform manifest. Verify it with `docker buildx imagetools
  inspect` on the full image reference. This alone does not make the build
  reproducible: APT uses live repositories without version pins or a snapshot.
