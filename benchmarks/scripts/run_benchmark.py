#!/usr/bin/env python3
"""Run ``bench`` in the running lab and copy the results to this machine.

Runs on the host, to record what a container cannot see: the Git revision, the
image IDs and the Docker version. Extra arguments go to ``bench``::

    python benchmarks/scripts/run_benchmark.py --reps 100
"""

import json
import platform
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ["docker", "compose", "-f", str(ROOT / "docker" / "docker-compose.yml")]


def output(*command: str) -> str | None:
    try:
        return subprocess.run(
            command, cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def main(arguments: list[str]) -> int:
    changes = output("git", "status", "--porcelain")
    info = {
        "git_revision": output("git", "rev-parse", "HEAD"),
        "git_uncommitted_changes": None if changes is None else bool(changes),
        "image_ids": {
            image: output("docker", "image", "inspect", "--format", "{{.Id}}", image)
            for image in ("pqc-gateway:base", "pqc-gateway-client:local")
        },
        "docker_version": output("docker", "version", "--format", "{{.Server.Version}}"),
        "compose_version": output("docker", "compose", "version", "--short"),
        "os": platform.platform(),
        "command": ["run_benchmark.py", *arguments],
    }
    remote = f"/tmp/pqc-results/{datetime.now(UTC):%Y%m%dT%H%M%S%f}"
    bench = subprocess.run(
        [*COMPOSE, "exec", "-T", "client", "python3", "-m", "pqc_gateway.cli", "bench",
         *arguments, "--out", remote, "--host-info", json.dumps(info)],
        check=False,
    )
    local = ROOT / "benchmarks" / "results"
    # Copy also after a failed run: partial data is kept.
    copy = subprocess.run([*COMPOSE, "cp", f"client:{remote}/.", str(local)], check=False)
    if copy.returncode == 0:
        print(f"Results copied to {local}")
    return bench.returncode or copy.returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
