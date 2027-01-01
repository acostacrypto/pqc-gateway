# ADR-0003: comparison groups, sample size and measurement utility

- **Status:** Accepted
- **Date:** 2026-12-27
- **Updates:** [ADR-0002](ADR-0002-tls-lab-stack-and-trust.md)

## Context

The first plan compared `X25519` with `X25519MLKEM768` and left further groups
to a later design session. The experiment now compares several classical and
several hybrid groups, so it needs both OpenSSL's `default` provider and
`oqsprovider`, and it needs CPU time per handshake on both endpoints, which
`openssl s_server` and `s_client` do not report.

## Decision

1. **Compare 16 groups over TLS 1.3**, arranged in four families that share
   their classical component. The table is in
   [`methodology.md`](../methodology.md#conditions-and-controls). P-384 and
   P-521 use their TLS group names, `secp384r1` and `secp521r1`.
2. **Use `x448_mlkem768` for the X448 ML-KEM hybrid.** The requested
   `X448MLKEM1024` exists in neither OpenSSL 3.5.10 nor the pinned
   `oqs-provider`, and the project does not compose its own hybrids.
3. **Enable `x25519_bikel1` with a one-line patch to `oqs-provider`.** Upstream
   ships BIKE L1 groups disabled for TLS. In
   `oqsprov/oqsprov_capabilities.c`, the minimum TLS and DTLS versions of code
   point 65042 change from `-1` to 1.3. The build applies the patch after
   fetching the pinned commit and fails if the line does not match.
4. **Run 100 measured attempts per group**, after five warm-ups. Protocol
   version 3 later raised this to 1,000
   ([methodology](../methodology.md#run-protocol)).
5. **Use the OpenSSL configuration built into the image**, with `default` and
   `oqsprovider` active, for every condition. Record the provider that
   supplies each group. This replaces the default-provider-only reference
   route of ADR-0002.
6. **Build a small C utility on `libssl`**, in `src/cpp/`, with a server and a
   client mode. It measures handshake time, CPU time per endpoint, TLS bytes
   and the negotiated group. Python orchestrates it and writes the results.
7. **Keep certificates and trust as in ADR-0002**: short-lived ECDSA P-256
   demo CA and server certificate generated at startup. The server key stays
   with the server; the client receives only the CA certificate.
8. **Keep `s_server` and `s_client` for the lab's first milestone and its
   healthcheck.** Reference measurements use the C utility only.

## Verification

On 2026-12-27, a native x86_64 build of the pinned sources with the patch
negotiated each of the 16 groups 20 times out of 20 between `s_client` and a
single `s_server`, verifying the demo certificate and name. The Docker lab was
then built and each group negotiated once from the client container
(`tests/integration/test_tls_lab.py`).

## Consequences

- The patched provider differs from upstream. Report the patch with every
  result that includes `x25519_bikel1`.
- The server lists its accepted groups in `EncryptedExtensions`, so the list
  length affects transferred bytes. Keep the same list for all conditions.
- Differences between groups include differences between implementations:
  OpenSSL native code, liboqs portable code and liboqs code using CPU
  extensions. Results describe this build, not the algorithms in general.
- Families pair components of different nominal security strength (for
  example, `x25519_bikel1` and `X25519MLKEM768`). Compare by family and state
  the level of each component.
- Authentication stays classical. Only key establishment changes.
- BIKE has a non-zero decapsulation failure rate and, with HQC, comes from an
  experimental library. Failures are kept and reported.
- The server used for comparison accepts all 16 groups and each client offers
  exactly one. Hybrid-only and compatibility policies are tested separately.
