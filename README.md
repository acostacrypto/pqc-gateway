# PQC-Gateway

[![CI](https://github.com/acostacrypto/pqc-gateway/actions/workflows/ci.yml/badge.svg)](https://github.com/acostacrypto/pqc-gateway/actions/workflows/ci.yml)
[![Security](https://github.com/acostacrypto/pqc-gateway/actions/workflows/security.yml/badge.svg)](https://github.com/acostacrypto/pqc-gateway/actions/workflows/security.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

PQC-Gateway is a portfolio project studying what changes when TLS 1.3 uses
hybrid key establishment instead of classical X25519. It is designed for
local experiments with synthetic traffic.

**Current status: repository scaffold.** The repository contains a
container build for OpenSSL and OQS, a Python CLI skeleton, unit tests, and
GitHub Actions workflow definitions. The Compose containers are on standby;
there is no runnable TLS lab, gateway backend or benchmark result yet.

## Run the implemented checks

From the repository root, validate the Compose configuration, build both
images and inspect the OpenSSL image. Use Docker Compose with BuildKit and
support for `service:` build contexts. Building and running the images
requires a working Docker daemon and network access to fetch dependencies.
Compose builds the gateway image as the client's base; no manual prebuild
is needed on a clean checkout.

```bash
docker compose -f docker/docker-compose.yml config --quiet
docker compose -f docker/docker-compose.yml build
docker run --rm pqc-gateway:base openssl version
docker run --rm pqc-gateway:base openssl list -providers
```

The provider listing shows what is loaded in the image. It does not test
TLS negotiation. The Dockerfile pins both OQS sources to
[exact Git commits](docs/architecture.md#oqs-source-pins) and the default
base image by digest, but Ubuntu packages can still change.

To inspect the Python command and run the existing unit tests with Python
3.11 or newer and Git:

```bash
python -m pip install -e ".[dev]"
python -m pqc_gateway.cli --help
pytest
ruff check .
```

## Repository guide

| Path | Contents |
|---|---|
| [`docker/`](docker/) | OpenSSL/OQS image, Python client image and Compose definition. |
| [`src/python/pqc_gateway/`](src/python/pqc_gateway/) | Python command-line scaffold. |
| [`tests/unit/`](tests/unit/) | Tests for the package, CLI and OQS source pins. |
| [`.github/workflows/`](.github/workflows/) | CI, security checks and release workflow definitions. |
| [`docs/architecture.md`](docs/architecture.md) | Current architecture and design decisions. |
| [`docs/methodology.md`](docs/methodology.md) | Protocol for the experiment; no measured results yet. |

See [`CONTRIBUTING.md`](CONTRIBUTING.md) for the PR workflow,
[`SECURITY.md`](SECURITY.md) for the reporting policy and
[`CITATION.cff`](CITATION.cff) for citation metadata. The repository is
licensed under [MIT](LICENSE); third-party components retain their licenses.
