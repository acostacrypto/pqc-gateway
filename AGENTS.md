# Working on PQC-Gateway

## Purpose and scope

PQC-Gateway is a public portfolio project for DevSecOps, application security,
applied cryptography research and technical education. It studies the cost of
TLS 1.3 hybrid key establishment over a classical baseline in a controlled
local environment. Use existing TLS and cryptographic implementations. The
project is an experimental lab for synthetic traffic.

The reproducible TLS lab and a minimal gateway, which terminates TLS and proxies
to a synthetic HTTP backend, are in place. Develop the EdTech material in a later
session, using the lab and its measured results.

## Current repository

- `docker/Dockerfile.gateway` builds OpenSSL 3.5.10, `liboqs` and `oqs-provider`.
  It also builds `tlsbench` and nginx. Both OQS sources use exact Git commit
  pins; Ubuntu packages are not pinned, so the image is not a fully pinned
  experiment environment. `docker/Dockerfile.client` adds Python to that image.
- `docker/docker-compose.yml` runs in `tls-lab` a TLS 1.3 `s_server` with generated demo
  certificates (port 4433: all 16 groups; 4435: `tlsbench`; 4434 and 4436–4438:
  the policy profiles of `docker/tls-profiles.conf`, ADR-0004)
  and a client that trusts only the demo CA. The healthcheck verifies a
  handshake on 4433 and 4434. `gateway` (nginx, port 8443, `PQC_PROFILE`) forwards
  to the synthetic `backend` on an internal network (ADR-0005).
- `src/python/pqc_gateway/cli.py` has `check`, one verified connection, and the
  `bench`, which runs the experiment through `tlsbench worker` and writes CSV
  and metadata. `benchmarks/scripts/run_benchmark.py` runs it from the host and
  `analyze.py` summarises a run. `tests/unit/` needs no
  Docker; `tests/integration/` builds and runs the lab and the gateway when
  `PQC_LAB_TEST=1`. `notebooks/` holds no notebooks.
- `.github/workflows/` contains CI and security workflows, and a disabled release
  workflow that has never published an image. Actions are pinned by commit and
  the scanners by digest in `.github/scanners/` (ADR-0006).

## Accepted direction

- Compare 16 TLS 1.3 groups (4 classical, 12 hybrid with ML-KEM, BIKE or HQC)
  using the image's `default` and `oqsprovider` configuration. See
  `docs/adr/ADR-0003-comparison-groups-and-measurement.md`. A group listed by
  OpenSSL does not prove it was negotiated or supplied by OQS.
- Keep the hybrid-only profiles and the separately selected compatibility
  profile, with its classical negotiation documented (ADR-0004). The lab client
  trusts the generated demo CA automatically while validating the certificate
  and server name. Give the client only public trust material;
  don't change the host trust store or bake private keys into images.
- The benchmark must capture client-side elapsed TLS handshake time, TLS bytes
  by direction, client and server CPU time, and connection outcomes, using a C
  utility on `libssl` in `src/cpp/`. Report median and IQR. Compare each hybrid
  with the classical group of its family, block by block. Run five warm-ups and 1,000 measured
  attempts per condition in interleaved blocks. Retain failures and publish raw
  CSV, environment metadata and reproducible analysis. See
  `docs/methodology.md` for metric boundaries and the output schema.
- CI requirements and SBOM coverage are in ADR-0006. Gates on a release are still
  to be decided. Use the existing passing checks when developing and add
  integration coverage alongside changes to the lab.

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
does not prove that the containers build or that TLS works. Test the lab from a
clean checkout and verify the group actually negotiated, not just the configured
group or available algorithms.

Record technical decisions in `docs/adr/`; `docs/architecture.md` describes the
current topology. Keep `README.md` focused on implemented
features and commands. `docs/portafolio_pqc.md` and
`docs/plan_ejecucion_pqc_gateway.md` are private local planning documents. Do not
stage or publish them. Agents must be able to work from this file and other
tracked public documents without those two files.

Keep demo keys, tokens, generated reports and bulk data out of Git. Publish
useful benchmark outputs as artifacts tied to the code and environment that
produced them. Open focused pull requests against `main` with verification
details, following `CONTRIBUTING.md`.
