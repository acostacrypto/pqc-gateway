# Working on PQC-Gateway

## Purpose and scope

PQC-Gateway is a public portfolio project for DevSecOps, application security,
applied cryptography research and technical education. It studies the cost of
TLS 1.3 hybrid key establishment over a classical baseline in a controlled
local environment. Use existing TLS and cryptographic implementations. The
project is an experimental lab for synthetic traffic.

Deliver the reproducible TLS lab first. A minimal gateway that terminates TLS
and proxies to a synthetic HTTP backend is the next milestone. Develop the
EdTech material in a later session, using the lab and its measured results.

## Current repository

- `docker/Dockerfile.gateway` builds OpenSSL 3.5.10, `liboqs` and `oqs-provider`.
  Both OQS sources use exact Git commit pins; the image is still a scaffold,
  not a fully pinned experiment environment. `docker/Dockerfile.client` adds
  Python to that image.
- `docker/docker-compose.yml` defines gateway and client containers that wait on
  standby. There is no TLS listener, backend or end-to-end handshake test yet.
  The current healthcheck lists providers; it does not check TLS readiness.
- `src/python/pqc_gateway/cli.py` exposes the planned `bench` CLI. Measurement
  is unimplemented. `tests/unit/` checks the CLI skeleton; `tests/integration/`,
  `benchmarks/scripts/` and `notebooks/` are placeholders.
- `.github/workflows/` contains CI, security and release workflows. The release
  workflow exists as code; it is not evidence of a verified published image.

## Accepted direction

- OpenSSL 3.5 LTS's default provider is the reference route. Keep
  `liboqs`/`oqs-provider` for experimental algorithms, including investigation of
  HQC and Classic McEliece. Check library support, provider exposure and
  actual TLS negotiation separately. The set of additional hybrid groups and
  their mapping to profiles must be decided in a dedicated session. A group
  listed by OpenSSL does not prove it was negotiated or supplied by OQS.
- Plan for multiple hybrid-only profiles and a separately selected compatibility
  profile with clearly documented classical negotiation. The lab client will
  trust the generated demo certificate or CA automatically while validating the
  certificate and server name. Give the client only public trust material;
  don't change the host trust store or bake private keys into images.
- The benchmark must capture client-side elapsed TLS handshake time, TLS bytes
  by direction, client and server CPU time, and connection outcomes. Report
  median and IQR to show variability. Use `X25519` and `X25519MLKEM768` as the
  primary comparison, with the provider, certificate and other controls recorded.
  Run five warm-ups and at least 30 measured attempts per condition in
  interleaved blocks. Retain failures and publish raw CSV, environment metadata
  and reproducible analysis. See `docs/methodology.md` for metric boundaries
  and the output schema.
- Decisions on CI requirements, SBOM coverage and release gates belong in a
  separate session. Use the existing passing checks when developing and add
  integration coverage alongside the lab.

## Where to work and how to verify

Run commands from the repository root:

```bash
python -m pip install -e ".[dev]"
pytest
ruff check .
docker compose -f docker/docker-compose.yml config --quiet
docker build -f docker/Dockerfile.gateway -t pqc-gateway:base .
```

The Docker build requires access to a Docker daemon. The Compose config check
does not prove that the containers build or that TLS works. When the lab is
implemented, test from a clean checkout and verify the group actually
negotiated, not just the configured group or available algorithms.

Record technical decisions in `docs/adr/`; `docs/architecture.md` describes the
current topology and the planned stages. Keep `README.md` focused on implemented
features and commands. `docs/portafolio_pqc.md` and
`docs/plan_ejecucion_pqc_gateway.md` are private local planning documents. Do not
stage or publish them. Agents must be able to work from this file and other
tracked public documents without those two files.

Keep demo keys, tokens, generated reports and bulk data out of Git. Publish
useful benchmark outputs as artifacts tied to the code and environment that
produced them. Open focused pull requests against `main` with verification
details, following `CONTRIBUTING.md`.
