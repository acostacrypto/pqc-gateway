# ADR-0007: Hardening of the lab's containers

- **Status:** Accepted
- **Date:** 2027-01-01

## Context

The containers ran as an unprivileged user, but kept the default capabilities, a
writable root filesystem and no limit on processes.

## Decision

Every service in `docker/docker-compose.yml` has:

- no Linux capabilities (`cap_drop: [ALL]`) and `no-new-privileges`;
- a read-only root filesystem;
- at most 128 processes.

What has to be written goes to a volume or a `tmpfs`: private keys and nginx
files to `/run/pqc-server`, CA certificates to their volumes, benchmark output to
the `bench-results` volume and temporary files of the client to `/tmp`.

There is no CPU or memory limit, so that the limits do not shape the
measurements.

## Consequences

- `run_benchmark.py` writes to the results volume, because `docker compose cp`
  cannot read a `tmpfs`. Results stay there until `down --volumes`.
- Benchmark runs made before this change ran in the earlier containers. No effect
  on the timings is expected, but it has not been measured: compare only runs
  made with the same configuration.
- A new service, or a new path that a service writes, has to be declared.
