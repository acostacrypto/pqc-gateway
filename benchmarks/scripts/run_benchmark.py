#!/usr/bin/env python3
"""Build the lab from this checkout, run ``bench`` in it and copy the results here.

Runs on the host, to record what a container cannot see. It builds and starts the
lab itself, and checks the running containers, so that the recorded Git revision is
the code that was measured. Other arguments go to ``bench``::

    python benchmarks/scripts/run_benchmark.py --reps 100
"""

import argparse
import json
import os
import platform
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ["docker", "compose", "-f", str(ROOT / "docker" / "docker-compose.yml")]
RESULTS = ROOT / "benchmarks" / "results"
# The measured services and the images Compose builds for them.
SERVICES = {"gateway": "pqc-gateway:base", "client": "pqc-gateway-client:local"}
LABEL = "org.opencontainers.image.revision"


def output(*command: str) -> str | None:
    try:
        return subprocess.run(
            command, cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def fail(message: str) -> int:
    print(f"run_benchmark: {message}", file=sys.stderr)
    return 2


def running_image(service: str) -> tuple[str, str] | None:
    """Return the image ID and the revision label of a service's running container."""
    container = output(*COMPOSE, "ps", "-q", service)
    if not container:
        return None
    found = output(
        "docker", "inspect", "--format",
        f'{{{{.Image}}}} {{{{index .Config.Labels "{LABEL}"}}}}', container,
    )
    image, _, revision = (found or "").partition(" ")
    return (image, revision) if image else None


def main(arguments: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n")[0],
        epilog="Other arguments go to bench, for example --reps 5.",
        allow_abbrev=False,
    )
    parser.add_argument("--out", type=Path, default=RESULTS, help="Output directory on this host.")
    parser.add_argument(
        "--allow-uncommitted",
        action="store_true",
        help="Trial run: measure code that no commit identifies. The metadata says so.",
    )
    options, passed = parser.parse_known_args(arguments)
    if "--host-info" in (argument.split("=")[0] for argument in passed):
        return fail("--host-info is set by this script")

    revision = output("git", "rev-parse", "HEAD")
    changes = output("git", "status", "--porcelain")
    committed = bool(revision) and changes == ""
    if not committed and not options.allow_uncommitted:
        return fail(
            "the checkout has uncommitted changes or no Git revision, so the results could not "
            "be traced to their code. Commit first, or pass --allow-uncommitted for a trial run."
        )
    built = revision if committed else f"{revision or 'unknown'}-uncommitted"

    # The build is cached, so this is quick when the running lab is up to date.
    up = subprocess.run(
        [*COMPOSE, "up", "--build", "-d", "--wait", *SERVICES],
        check=False, env=os.environ | {"PQC_REVISION": built},
    )
    if up.returncode:
        return fail("the lab did not start")
    images = {service: running_image(service) for service in SERVICES}
    for service, image in images.items():
        if image is None or image[1] != built:
            return fail(f"{service} does not run revision {built}: {image}")

    server_hash = output(*COMPOSE, "exec", "-T", "gateway", "sha256sum", "/opt/ossl/bin/tlsbench")
    info = {
        "git_revision": revision,
        "git_uncommitted_changes": None if changes is None else bool(changes),
        "image_revision": built,
        "image_ids": {SERVICES[service]: image[0] for service, image in images.items()},
        "server_tlsbench_sha256": server_hash.split()[0] if server_hash else None,
        "docker_version": output("docker", "version", "--format", "{{.Server.Version}}"),
        "compose_version": output("docker", "compose", "version", "--short"),
        "os": platform.platform(),
        "command": ["run_benchmark.py", *arguments],
    }
    remote = f"/tmp/pqc-results/{datetime.now(UTC):%Y%m%dT%H%M%S%f}"
    bench = subprocess.run(
        [*COMPOSE, "exec", "-T", "client", "python3", "-m", "pqc_gateway.cli", "bench",
         *passed, "--out", remote, "--host-info", json.dumps(info)],
        check=False,
    )
    options.out.mkdir(parents=True, exist_ok=True)
    # Copy also after a failed run: partial data is kept.
    copy = subprocess.run(
        [*COMPOSE, "cp", f"client:{remote}/.", str(options.out)], check=False
    )
    if copy.returncode == 0:
        print(f"Results copied to {options.out}")
    return bench.returncode or copy.returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
