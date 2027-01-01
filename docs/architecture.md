# PQC-Gateway architecture

## Current implementation

`docker/Dockerfile.gateway` builds OpenSSL 3.5.10, `liboqs`, `oqs-provider`,
the `tlsbench` measurement utility and nginx, then copies the installed tree
into a runtime image. Both OQS sources use
exact Git commit pins. OpenSSL configuration loads `default` and
`oqsprovider`; the build lists the providers and exercises ML-KEM and
ML-DSA operations. Those tests neither identify which provider supplied the
operations nor demonstrate TLS group negotiation.

OpenSSL 3.5.10 is a [3.5 LTS security patch][openssl-release]. The build
checks the tarball against the [SHA-256 published by OpenSSL][openssl-sha256]
before extraction; the release URL and digest must be updated together.

[openssl-release]: https://github.com/openssl/openssl/releases/tag/openssl-3.5.10
[openssl-sha256]: https://github.com/openssl/openssl/releases/download/openssl-3.5.10/openssl-3.5.10.tar.gz.sha256

Before building `oqs-provider`, `docker/enable-x25519-bikel1.sh` enables one
group that upstream ships disabled
([ADR-0003](adr/ADR-0003-comparison-groups-and-measurement.md)).

`docker/Dockerfile.client` extends that image with Python and the CLI. All
containers run as an unprivileged user, without capabilities and with a
read-only root filesystem ([ADR-0007](adr/ADR-0007-container-hardening.md)).
`docker/docker-compose.yml` runs four services and publishes no host port:

- `tls-lab` generates an ECDSA P-256 demo CA and server certificate at each
  start, then runs `openssl s_server` listeners for TLS 1.3: port 4433
  accepts the 16 compared groups, and each
  [policy profile](adr/ADR-0004-tls-policy-profiles.md) has its own port
  (4434, 4436, 4437 and 4438).
  The CA key is deleted after signing and the server key stays on a `tmpfs`.
  Its healthcheck waits for a verified `X25519MLKEM768` handshake on 4433 and
  4434, then only checks that all ports listen.
- `client` mounts only the CA certificate, read-only. `pqc_gateway.cli check`
  verifies the certificate, server name, TLS version and negotiated group.

Also in `tls-lab`, port 4435 is the server mode of `tlsbench`
([`src/cpp/`](../src/cpp/)), the measurement utility built into the image; it
accepts the 16 groups. The listeners of `tls-lab` handle one connection at a
time.
`pqc_gateway.cli bench` drives `tlsbench` from the client container, and
`benchmarks/scripts/run_benchmark.py` runs it from the host.

The other two services, `gateway` and `backend`, are described below.

### OQS source pins

| Source | Upstream release | Git commit |
|---|---|---|
| `liboqs` | [0.16.0](https://github.com/open-quantum-safe/liboqs/releases/tag/0.16.0) | [`5a1a854b0dc9f2141bdc771c555ee60c37950183`](https://github.com/open-quantum-safe/liboqs/commit/5a1a854b0dc9f2141bdc771c555ee60c37950183) |
| `oqs-provider` | [0.12.0](https://github.com/open-quantum-safe/oqs-provider/releases/tag/0.12.0) | [`7e9d095aff7967fab9a8ce693e3da5357dc59d58`](https://github.com/open-quantum-safe/oqs-provider/commit/7e9d095aff7967fab9a8ce693e3da5357dc59d58) |

The provider release notes describe support for OpenSSL 3.5 and the changes
in `liboqs` 0.16.0. The build fetches each commit by its full SHA and checks
the fetched commit before checkout. When updating the pair, resolve the
upstream release tags to commits, update the pins and this table, and rerun
the image build and provider smoke test. `LIBOQS_REF` and `OQS_PROVIDER_REF`
build arguments accept full lowercase Git commit SHAs only, not tags or
branches. These pins fix the OQS sources, not every image input: the default
Ubuntu base image is pinned by digest, but apt packages are still mutable.

## The TLS lab and its measurements

```mermaid
flowchart LR
    C[Lab client] -->|TLS 1.3| S[TLS test server]
    P[Public demo trust material] --> C
    H[Benchmark harness] --> C
    C --> R[Measurements and connection outcomes]
    S --> R
```

The lab compares 16 TLS 1.3 groups with the image's `default` and
`oqsprovider` configuration, as listed in
[`methodology.md`](methodology.md#conditions-and-controls). A small C utility
on `libssl` measures each handshake on both endpoints. For every connection,
report the negotiated group and distinguish hybrid-only policy from the
separately selected compatibility policy.

The client uses the supplied demo trust material automatically and verifies
the certificate and hostname. The server's private key stays with the
server. The lab uses its own trust configuration and container network;
the intended default needs no host port mapping.

Benchmark the TLS handshake in this topology using
[`methodology.md`](methodology.md). Record the implementation, configuration
and observed outcome for each condition.

## The gateway

```mermaid
flowchart LR
    C[Lab client] -->|TLS 1.3| G[Gateway / TLS termination]
    G -->|HTTP on internal network| B[Synthetic backend]
```

Implemented as described in [ADR-0005](adr/ADR-0005-gateway.md). The `gateway`
service runs nginx on port 8443 with one
[policy profile](adr/ADR-0004-tls-policy-profiles.md) and its own ephemeral CA.
The `backend` service is only on an internal network and answers with its
identity and the TLS group the gateway reports. `pqc_gateway.cli request` sends
one verified request. Report any gateway measurement separately from lab
handshake measurements.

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
integration, [ADR-0002](adr/ADR-0002-tls-lab-stack-and-trust.md) for trust and
negotiation profiles, and
[ADR-0003](adr/ADR-0003-comparison-groups-and-measurement.md) for the compared
groups and measurement.
