# ADR-0006: CI gates and SBOM

- **Status:** Accepted
- **Date:** 2026-12-29

## Context

CI built the image but did not run the lab, the scans never failed a build, the
Dockerfiles were not checked, and the SBOM missed `liboqs`, `oqs-provider` and
`tlsbench`. Image scanners read the package database, so they do not cover what
is compiled from source.

## Decision

A pull request is blocked by:

| Gate | Fails on |
|---|---|
| Lab and gateway tests in Docker | Any failure |
| Trivy, gateway and client images | HIGH or CRITICAL with a fix available |
| Trivy, repository | HIGH or CRITICAL with a fix available |
| Trivy, Dockerfile configuration | HIGH or CRITICAL |
| Grype, components compiled from source | High or Critical, fix or not |

- The components are declared from the pins in `docker/Dockerfile.gateway` by
  `.github/scripts/compiled_components.py`, which also completes the image SBOM.
- A canary with known vulnerabilities must be matched, so that a scanner that
  matches nothing does not pass as a clean result.
- Exceptions go in `.trivyignore.yaml` or `.grype.yaml`, with a reason and an
  expiry date.
- Containers run as an unprivileged user, and runtime images upgrade the
  distribution packages.
- The gates run inside the already required checks, so branch protection does
  not change.

## Consequences

- A new vulnerability can turn an unrelated pull request red. The weekly
  security run shows it sooner.
- `apt-get upgrade` makes the image depend on the day it is built.
- Matching by CPE can report a false positive or miss an advisory. It does not
  replace watching the upstream announcements.
- Not covered yet: pinning actions and scanner images by digest, Dependabot and
  gates on the release workflow.

## Assessed findings

**CVE-2026-104254, `liboqs` 0.16.0 (Medium): the image is not affected**
(assessed 2026-12-29). The flaw is an over-read while verifying a truncated LMS
or HSS signature, and only exists in builds with `OQS_ENABLE_SIG_STFL_LMS=ON`.
This build leaves it undefined, as `oqsconfig.h` in the image shows, and the
project uses `liboqs` only for key exchange. Grype matches by version, so it
keeps reporting the finding. It does not block, and no exception is recorded.

Upgrading to `liboqs` 0.17.0 is pending as a separate change: it has to be
tested with `oqs-provider` and the BIKE L1 patch, and it changes the measured
stack, so it needs a new reference run.
