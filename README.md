# PQC-Gateway

[![CI](https://github.com/acostacrypto/pqc-gateway/actions/workflows/ci.yml/badge.svg)](https://github.com/acostacrypto/pqc-gateway/actions/workflows/ci.yml)
[![Security](https://github.com/acostacrypto/pqc-gateway/actions/workflows/security.yml/badge.svg)](https://github.com/acostacrypto/pqc-gateway/actions/workflows/security.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

A local lab that measures **what hybrid post-quantum key establishment costs in
TLS 1.3**, with the code, the protocol and the data needed to check the answer.
It is a portfolio project for experiments with synthetic traffic, not for
production.

## Main result

On one laptop, replacing `x25519` with the hybrid `X25519MLKEM768` added
**0.19 to 0.21 ms** per handshake (median of paired differences, two runs of
100 attempts per group) and **2302 bytes**, and every attempt succeeded. The
other 11 hybrids, which use experimental libraries, cost more: the slowest,
`p521_hqc5`, took 86 ms per handshake against 7.5 ms for `secp521r1`. These are
local measurements without network latency or loss.

![Median handshake time, CPU time and bytes of the 16 groups](docs/results/2026-12-29-reference-run/chart.svg)

[Full report, method and limits](docs/results/2026-12-29-reference-run/README.md).

## What is in the repository

- A Docker lab with OpenSSL 3.5, `liboqs` and `oqs-provider` built from pinned
  sources, and 16 [compared groups](docs/methodology.md#conditions-and-controls).
- A C utility, [`tlsbench`](src/cpp/README.md), that measures time, CPU and
  bytes of one handshake, and a [protocol](docs/methodology.md) to compare
  groups with it.
- A minimal gateway that terminates TLS with a hybrid-only or compatibility
  [policy](docs/adr/ADR-0004-tls-policy-profiles.md).
- CI that runs the lab, blocks on vulnerabilities and produces an SBOM
  ([ADR-0006](docs/adr/ADR-0006-ci-gates-and-sbom.md)).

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

The same `up` command starts the gateway: nginx on `gateway:8443`, with a
backend that only it can reach ([ADR-0005](docs/adr/ADR-0005-gateway.md)).

```bash
docker compose -f docker/docker-compose.yml exec client python3 -m pqc_gateway.cli request --profile strict-standard
```

The gateway runs one profile, `strict-standard` by default. To start it with
another:

```bash
PQC_PROFILE=compatible docker compose -f docker/docker-compose.yml up -d --wait gateway
```

```bash
docker compose -f docker/docker-compose.yml exec client python3 -m pqc_gateway.cli request --profile compatible --group x25519
```

## Run the benchmark

With Python 3.11 or newer on the host and no uncommitted changes:

```bash
python benchmarks/scripts/run_benchmark.py
```

It builds and starts the lab from the current commit, runs 5 warm-ups and 1,000
measured attempts per group, a few minutes, and writes a CSV and a metadata file
to `benchmarks/results/`. Add `--reps 5` for a quick pilot, and
`--allow-uncommitted` to try changes that are not committed yet. For a reference
run, pin server and client and prepare the machine as
[`docs/methodology.md`](docs/methodology.md#conditions-of-the-machine) says.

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

To inspect the Python command and run the unit tests with Python
3.11 or newer and Git:

```bash
python -m pip install -e ".[dev]"
python -m pqc_gateway.cli --help
pytest
ruff check .
```

`pytest` skips the Docker tests. To build the images and run them,
run `PQC_LAB_TEST=1 pytest tests/integration`.

## Repository guide

| Path | Contents |
|---|---|
| [`docker/`](docker/) | OpenSSL/OQS image, TLS server scripts, client image and Compose definition. |
| [`src/python/pqc_gateway/`](src/python/pqc_gateway/) | Connection check, gateway request, benchmark and synthetic backend. |
| [`src/cpp/`](src/cpp/) | The measurement utility. |
| [`benchmarks/`](benchmarks/) | Scripts that run and analyse a benchmark. |
| [`tests/`](tests/) | Unit tests, and integration tests that run the lab in Docker. |
| [`.github/workflows/`](.github/workflows/) | CI and security checks, and a disabled release workflow. |
| [`docs/architecture.md`](docs/architecture.md) | Current architecture and design decisions. |
| [`docs/methodology.md`](docs/methodology.md) | Protocol for the experiment. |
| [`docs/reproduction.md`](docs/reproduction.md) | How to reproduce the lab, the figures and a run. |
| [`docs/negotiation-evidence.md`](docs/negotiation-evidence.md) | Example negotiations and how to read them. |
| [`CHANGELOG.md`](CHANGELOG.md) | What changed, by pull request. |
| [`docs/results/`](docs/results/) | Published runs, their analyses and the licence of the data. |

See [`CONTRIBUTING.md`](CONTRIBUTING.md) for the PR workflow,
[`SECURITY.md`](SECURITY.md) for the reporting policy and
[`CITATION.cff`](CITATION.cff) for citation metadata.

## Licences

- Code: [MIT](LICENSE). Third-party components retain their licences.
- Benchmark data, published runs and their analyses:
  [CC BY 4.0](LICENSE-DATA). See [how to credit it](docs/results/README.md#licence-of-the-data).
