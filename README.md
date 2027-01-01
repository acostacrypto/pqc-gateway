# PQC-Gateway

[![CI](https://github.com/acostacrypto/pqc-gateway/actions/workflows/ci.yml/badge.svg)](https://github.com/acostacrypto/pqc-gateway/actions/workflows/ci.yml)
[![Security](https://github.com/acostacrypto/pqc-gateway/actions/workflows/security.yml/badge.svg)](https://github.com/acostacrypto/pqc-gateway/actions/workflows/security.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

PQC-Gateway is a portfolio project studying what changes when TLS 1.3 uses
hybrid key establishment instead of classical X25519. It is designed for
local experiments with synthetic traffic.

**Current status: TLS lab and minimal gateway.** Docker Compose starts a TLS 1.3 server with
short-lived demo certificates, and a client makes a verified connection with
any of the 16 [compared groups](docs/methodology.md#conditions-and-controls).
A benchmark measures all groups with a C utility,
[`tlsbench`](src/cpp/README.md). The first
[reference run](docs/results/2026-12-29-reference-run/README.md) is analysed.
A gateway terminates TLS and forwards to a synthetic HTTP
backend.

## Run the TLS lab

From the repository root, with a working Docker daemon, Docker Compose with
BuildKit and support for `service:` build contexts, and network access to fetch
dependencies:

```bash
docker compose -f docker/docker-compose.yml up --build -d --wait
```

```bash
docker compose -f docker/docker-compose.yml exec client python3 -m pqc_gateway.cli check
```

The second command verifies the certificate and server name and reports the
negotiated group, `X25519MLKEM768` by default. Choose another with
`check --group x25519_hqc1`.

Port 4433 accepts the 16 groups and applies no policy. Four
[policy profiles](docs/adr/ADR-0004-tls-policy-profiles.md) have their own
ports: `strict-standard`, `strict-all` and `strict-code` accept only hybrid
groups, and `compatible` prefers a hybrid and also accepts a classical client.

A strict profile rejects a classical client, so this is expected to fail:

```bash
docker compose -f docker/docker-compose.yml exec client python3 -m pqc_gateway.cli check --profile strict-standard --group x25519
```

`compatible` picks the hybrid even if the client lists a classical group first:

```bash
docker compose -f docker/docker-compose.yml exec client python3 -m pqc_gateway.cli check --profile compatible --offer x25519:X25519MLKEM768
```

No port is published on the host. Stop the lab and
delete the demo certificate volume with:

```bash
docker compose -f docker/docker-compose.yml down --volumes
```

## Send a request through the gateway

The same `up` command starts the gateway: nginx on `proxy:8443`, with a
backend that only it can reach ([ADR-0005](docs/adr/ADR-0005-gateway.md)).

```bash
docker compose -f docker/docker-compose.yml exec client python3 -m pqc_gateway.cli request --profile strict-standard
```

The proxy runs one profile, `strict-standard` by default. To start it with
another:

```bash
PQC_PROFILE=compatible docker compose -f docker/docker-compose.yml up -d --wait proxy
```

```bash
docker compose -f docker/docker-compose.yml exec client python3 -m pqc_gateway.cli request --profile compatible --group x25519
```

## Run the benchmark

With Python 3.11 or newer on the host and no uncommitted changes:

```bash
python benchmarks/scripts/run_benchmark.py
```

It builds and starts the lab from the current commit, runs 5 warm-ups and 100
measured attempts per group and writes a CSV and a metadata file to
`benchmarks/results/`. See [`docs/methodology.md`](docs/methodology.md). Add
`--reps 5` for a quick pilot, and `--allow-uncommitted` to try changes that are
not committed yet.

Summarise the newest run as a report, a summary CSV and a chart:

```bash
python benchmarks/scripts/analyze.py
```

## Run the checks

The Dockerfile pins both OQS sources to
[exact Git commits](docs/architecture.md#oqs-source-pins), applies a
[one-line patch](docs/adr/ADR-0003-comparison-groups-and-measurement.md) to
`oqs-provider` and pins the default base image by digest, but Ubuntu packages
can still change.

To inspect the Python command and run the existing unit tests with Python
3.11 or newer and Git:

```bash
python -m pip install -e ".[dev]"
python -m pqc_gateway.cli --help
pytest
ruff check .
```

`pytest` skips the Docker lab test. To build the images and check all groups,
run `PQC_LAB_TEST=1 pytest tests/integration`.

## Repository guide

| Path | Contents |
|---|---|
| [`docker/`](docker/) | OpenSSL/OQS image, TLS server scripts, client image and Compose definition. |
| [`src/python/pqc_gateway/`](src/python/pqc_gateway/) | Connection check and benchmark commands. |
| [`tests/unit/`](tests/unit/) | Tests for the CLI, connection check, source pins and provider patch. |
| [`.github/workflows/`](.github/workflows/) | CI and security checks, and a disabled release workflow. |
| [`docs/architecture.md`](docs/architecture.md) | Current architecture and design decisions. |
| [`docs/methodology.md`](docs/methodology.md) | Protocol for the experiment and link to the first reference run. |

See [`CONTRIBUTING.md`](CONTRIBUTING.md) for the PR workflow,
[`SECURITY.md`](SECURITY.md) for the reporting policy and
[`CITATION.cff`](CITATION.cff) for citation metadata. The repository is
licensed under [MIT](LICENSE); third-party components retain their licenses.
