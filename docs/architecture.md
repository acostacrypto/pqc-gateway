# PQC-Gateway architecture

## Current implementation

`docker/Dockerfile.gateway` builds OpenSSL 3.5.5, `liboqs` and `oqs-provider`,
then copies the installed tree into a runtime image. The two OQS repositories
currently track `main`. OpenSSL configuration loads `default` and
`oqsprovider`; the build lists the providers and exercises ML-KEM and
ML-DSA operations. Those tests neither identify which provider supplied the
operations nor demonstrate TLS group negotiation.

`docker/Dockerfile.client` extends that image with Python and the CLI skeleton.
`docker/docker-compose.yml` puts the two standby services on a shared bridge
and maps host port 4433, where nothing is listening yet. Its healthcheck
lists providers. There is no backend or benchmark implementation.

## Target 1: reproducible TLS lab

```mermaid
flowchart LR
    C[Lab client] -->|TLS 1.3| S[TLS test server]
    P[Public demo trust material] --> C
    H[Benchmark harness] --> C
    C --> R[Measurements and connection outcomes]
    S --> R
```

The default provider in OpenSSL 3.5 LTS supplies the reference groups
`X25519` and `X25519MLKEM768`. OQS supports a separate experimental path
for additional algorithms. For both paths, report the negotiated group
and distinguish hybrid-only policy from the separately selected
compatibility policy.

The client uses the supplied demo trust material automatically and verifies
the certificate and hostname. The server's private key stays with the
server. The lab uses its own trust configuration and container network;
the intended default needs no host port mapping.

Benchmark the TLS handshake in this topology using
[`methodology.md`](methodology.md). Record the implementation, configuration
and observed outcome for each condition.

## Target 2: minimal gateway

```mermaid
flowchart LR
    C[Lab client] -->|TLS 1.3| G[Gateway / TLS termination]
    G -->|HTTP on internal network| B[Synthetic backend]
```

An existing proxy will terminate TLS with the validated lab policy and
forward HTTP requests to a synthetic backend. Keep the backend on an
internal network and verify forwarding with an identifiable backend
response. Report any proxy measurement separately from lab handshake
measurements.

## Trust boundaries and risks

- The client is outside the server's trust boundary. Validate TLS policy
  using negotiation outcomes, including a rejected connection when no
  permitted group is shared.
- The lab controls the choice of trust anchor; authentication remains a
  separate property from hybrid key establishment. Do not put private keys
  in images, client mounts or artifacts.
- Dependency versions, build inputs and configuration can affect both
  negotiation and measurements. Record them with results.
- Treat logs and captures as potentially sensitive. Use synthetic traffic
  and publish only the data needed to reproduce or interpret the experiment.

See [ADR-0001](adr/ADR-0001-liboqs-oqs-provider.md) for the original OQS
integration and [ADR-0002](adr/ADR-0002-tls-lab-stack-and-trust.md) for the
current decision on stack, negotiation profiles and trust.
