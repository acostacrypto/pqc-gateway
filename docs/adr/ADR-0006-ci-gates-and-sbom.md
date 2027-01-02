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
  matches nothing does not pass as a clean result. The report has to name
  CVE-2022-3602: a scanner that fails for another reason does not count.
- `pip-audit` audits every installed package but the packaging tools, and Bandit
  reads all the Python code. The unit tests run on Python 3.11, the oldest the
  project declares, and on 3.12, which reports coverage without gating on it.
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
- Gates on a release are in [their own section](#release-gates-2027-01-02).

## Pinned tools (2027-01-01)

The scanners ran as `:latest` with the Docker socket mounted, and the actions by
movable tag. In March 2026 malicious Trivy images were published, `latest`
included, and tags of `trivy-action` were moved
([advisory](https://github.com/aquasecurity/trivy/security/advisories/GHSA-69fq-xp46-6x23)).

- Actions are pinned by commit SHA. The scanners are pinned by digest in
  [`.github/scanners/docker-compose.yml`](../../.github/scanners/docker-compose.yml),
  the only place that names them.
- Scanners do not get the Docker socket. They read the checkout read-only, and
  images from a `docker save` archive. Workflow checkouts do not keep the token.
- Dependabot proposes updates weekly, seven days after a release. It does not
  cover the gateway image, because changing its inputs changes the measured stack.
- A tag no longer started `release.yml` until it had the
  [release gates](#release-gates-2027-01-02).

The first pins are the versions that passed on `main` on 2026-12-29 for Trivy,
Syft and the actions used there. A pin fixes what runs; it does not show that the
version is trustworthy. Still movable: the runner image, the BuildKit image that
`setup-buildx-action` starts, the Python tools installed with `pip`, and the
vulnerability databases, which have to be current.

## Release gates (2027-01-02)

A tag `vX.Y.Z` publishes the lab server and gateway image to
`ghcr.io/acostacrypto/pqc-gateway`. Before anything is published:

- the tagged commit is on `main` and the tag names the version in
  `pyproject.toml`;
- the security workflow passes on that commit;
- lint, unit tests and lab tests pass, and the image they built carries that
  commit;
- Trivy finds no HIGH or CRITICAL with a fix available in that image.

The image that is pushed is the one that was tested and scanned. It is signed by
digest, with its SBOM attached as an attestation, and each job has only the
write permission it needs. A manual run does everything but publish. To verify,
with the digest from the release notes:

```bash
cosign verify --certificate-identity "https://github.com/acostacrypto/pqc-gateway/.github/workflows/release.yml@refs/tags/v0.1.0" --certificate-oidc-issuer "https://token.actions.githubusercontent.com" "ghcr.io/acostacrypto/pqc-gateway@sha256:DIGEST"
```

The image holds no keys: the servers generate demo certificates at start-up. It
is a lab image, not a supported product. It is not rebuilt when a new
vulnerability appears, so check the date of the release. The client image is not
published.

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

**CVE-2026-120664, OpenSSL 3.5.10 (High in Grype): excepted until 2027-01-31**
(assessed 2027-01-01). Verifying a certificate chain whose leaf has an invalid
RFC 3779 address extension can take a disproportionate amount of work, a denial
of service. OpenSSL 3.5.11 has the fix and is not released yet.

The vulnerable code is in this image: OpenSSL builds RFC 3779 support by default.
It is not reachable in the intended use, because the servers ask for no client
certificate and the client connects only to the lab's servers, whose generated
certificates do not have the extension. Pointing the client at another server
would change that. The exception covers only OpenSSL 3.5.10, so it stops applying
with the upgrade, which changes the measured stack.
