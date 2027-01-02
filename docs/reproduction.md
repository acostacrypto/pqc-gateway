# Reproduce PQC-Gateway

A guide for someone who did not build the project. It checks three things: the
lab works from a clean clone, the published figures follow from the published
data, and the benchmark runs on your machine. Each part stands alone.

## What you need

- Linux, or Windows with WSL2, or macOS with Docker Desktop. Only Linux and WSL2
  have been tried.
- Docker with Compose and BuildKit.
- Git, and Python 3.11 or newer for parts 2 and 3.
- Network access to GitHub, Docker Hub and the Ubuntu package mirrors for the
  build. The build compiles OpenSSL, `liboqs`, `oqs-provider` and nginx, so it
  takes several minutes.

## 1. The lab, from a clean clone

```bash
git clone https://github.com/acostacrypto/pqc-gateway.git
```

```bash
cd pqc-gateway
```

```bash
docker compose -f docker/docker-compose.yml up --build -d --wait
```

A verified TLS 1.3 connection with a hybrid group:

```bash
docker compose -f docker/docker-compose.yml exec client python3 -m pqc_gateway.cli check
```

A request through the gateway to the backend:

```bash
docker compose -f docker/docker-compose.yml exec client python3 -m pqc_gateway.cli request --profile strict-standard
```

A classical client that a strict profile must reject. This one should fail:

```bash
docker compose -f docker/docker-compose.yml exec client python3 -m pqc_gateway.cli check --profile strict-standard --group x25519
```

[How to read the output](negotiation-evidence.md), with an example of each case.

## 2. The published figures, from the published data

This needs no Docker. From the repository root:

```bash
mkdir -p benchmarks/results/published
```

```bash
cd benchmarks/results/published
```

```bash
for run in bench-2026-12-29/20261229T090527.971377Z bench-2026-12-29-r2/20261229T092838.797724Z; do
  for file in csv meta.json; do
    curl -fsSLO "https://github.com/acostacrypto/pqc-gateway/releases/download/$run.$file"
  done
done
```

Compare the four digests with those in the
[report](results/2026-12-29-reference-run/README.md):

```bash
sha256sum 20261229T0*
```

```bash
cd ../../..
```

```bash
python benchmarks/scripts/analyze.py benchmarks/results/published/20261229T090527.971377Z.csv --compare benchmarks/results/published/20261229T092838.797724Z.csv
```

It notes on stderr that these two runs differ in revision and images and were
made on the same day. The report explains why. The files it writes must match
the published ones, so these commands print nothing:

```bash
for file in summary.csv chart.svg repeatability.md; do
  cmp "benchmarks/results/published/20261229T090527.971377Z.analysis/$file" "docs/results/2026-12-29-reference-run/$file"
done
```

## 3. The benchmark, on your machine

With no uncommitted changes. This is a short trial of a few attempts per group:

```bash
python benchmarks/scripts/run_benchmark.py --reps 5
```

```bash
python benchmarks/scripts/analyze.py
```

For figures worth comparing, drop `--reps 5` and prepare the machine as the
[methodology](methodology.md#conditions-of-the-machine) says. Expect your times
to differ from the published ones. Bytes should agree within a few, and each
hybrid should cost more than the classical group of its family. The published
runs have 100 attempts per group; the current protocol makes 1,000.

Stop the lab when you finish. This deletes the demo certificates and the results
kept in the Docker volume, not those already copied to `benchmarks/results/`:

```bash
docker compose -f docker/docker-compose.yml down --volumes
```

## Report what happened

Open an [issue](https://github.com/acostacrypto/pqc-gateway/issues) with:

- the commit (`git rev-parse HEAD`), operating system, CPU and Docker version;
- which parts worked, and the full output of any step that did not;
- where this guide was unclear or assumed something you did not have.

A failed attempt is a useful report. Do not attach private keys or files from
outside this repository.
