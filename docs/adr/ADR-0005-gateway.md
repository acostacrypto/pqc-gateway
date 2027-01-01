# ADR-0005: Minimal gateway with nginx

- **Status:** Accepted
- **Date:** 2026-12-29
- **Follows:** [ADR-0004](ADR-0004-tls-policy-profiles.md)

## Context

The gateway has to terminate TLS 1.3 with the lab's profiles, which include
groups from `oqs-provider` and OpenSSL's `/` preference levels, and forward
HTTP to a synthetic backend. The Ubuntu proxy packages link against the
distribution's OpenSSL, which has no ML-KEM.

## Decision

- **nginx 1.30.9, built in the gateway image against its OpenSSL 3.5.10.** The
  release tarball from the project's GitHub releases is checked against a
  SHA-256 recorded in the Dockerfile. That digest was computed from the
  download; the upstream PGP signature was not verified.
- **A separate `proxy` service**, so the lab and its measurements do not
  change. It has its own ephemeral CA; the client receives only that CA's
  certificate.
- **One profile per start**, chosen with `PQC_PROFILE` and read from
  `docker/tls-profiles.conf`. The default is `strict-standard`.
- **The backend is only on an internal network.** The client cannot reach it.
- **The proxy reports the negotiated group** in `X-TLS-Group`, replacing any
  value from the client. The backend calls it classical or hybrid only if it is
  one of the compared groups, and `unknown` otherwise.
- **The proxy resolves the backend again** every 5 s (`resolve` in an
  `upstream` block, with Docker's DNS). Before, a backend that came back with
  another address left the proxy answering 502 while it stayed healthy. After a
  restart of the backend, requests can fail for a few seconds. The proxy's
  healthcheck covers only the proxy.
- **Session tickets and cache are off**, so every connection does a full
  handshake.
- No port is published on the host.

## Consequences

- A compiled nginx, like the compiled OpenSSL, may be missing from the
  automatic SBOM. Resolved later by
  [ADR-0006](ADR-0006-ci-gates-and-sbom.md), which declares the compiled
  components from the pins.
- Updating nginx means updating its version and digest together.
- The proxy's performance is not measured; handshake figures come from the lab.
- The link between proxy and backend is plain HTTP inside one machine.
