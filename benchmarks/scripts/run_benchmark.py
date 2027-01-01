#!/usr/bin/env python3
"""Build the lab from this checkout, run ``bench`` in it and copy the results here.

Runs on the host, to record what a container cannot see. It builds and starts the
lab itself, and checks the running containers, so that the recorded Git revision is
the code that was measured. During the run it stops the gateway and its backend,
stretches the server's healthcheck and can pin server and client to CPUs. Other
arguments go to ``bench``::

    python benchmarks/scripts/run_benchmark.py --server-cpus 0 --client-cpus 2
"""

import argparse
import json
import os
import platform
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ["docker", "compose", "-f", str(ROOT / "docker" / "docker-compose.yml")]
RESULTS = ROOT / "benchmarks" / "results"
SYS = Path("/sys")
# One check after the start, and none during a run of a few minutes.
HEALTH_INTERVAL = "1h"
# The variables of docker-compose.yml that pin each measured service.
CPU_VARIABLES = {"gateway": "PQC_SERVER_CPUS", "client": "PQC_CLIENT_CPUS"}
# Services that take no part in a measurement.
IDLE = ("proxy", "backend")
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


def running_container(service: str) -> tuple[str, str, str] | None:
    """Return the image ID, revision label and CPU set of a service's container."""
    container = output(*COMPOSE, "ps", "-q", service)
    if not container:
        return None
    found = output(
        "docker", "inspect", "--format",
        f'{{{{.Image}}}}|{{{{index .Config.Labels "{LABEL}"}}}}|{{{{.HostConfig.CpusetCpus}}}}',
        container,
    )
    parts = (found or "").split("|")
    return (parts[0], parts[1], parts[2]) if len(parts) == 3 and parts[0] else None


def cpu_list(text: str) -> list[int]:
    """Expand a Linux CPU list such as ``0,2-3``."""
    if not re.fullmatch(r"\d+(-\d+)?(,\d+(-\d+)?)*", text):
        raise argparse.ArgumentTypeError(f"not a CPU list such as 0,2-3: {text}")
    ranges = (part.partition("-") for part in text.split(","))
    return sorted({n for low, _, high in ranges for n in range(int(low), int(high or low) + 1)})


def _cpus_argument(text: str) -> str:
    cpu_list(text)
    return text


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return None


def power_settings(cpus: list[int]) -> dict:
    """What the host says about CPU speed and power. ``None`` where it says nothing.

    Virtual machines, WSL2 included, usually hide all of it.
    """
    mains = [
        _read(supply / "online")
        for supply in sorted((SYS / "class" / "power_supply").glob("*"))
        if _read(supply / "type") == "Mains"
    ]
    base = SYS / "devices" / "system" / "cpu"
    return {
        "on_ac_power": "1" in mains if mains else None,
        "platform_profile": _read(SYS / "firmware" / "acpi" / "platform_profile"),
        "intel_no_turbo": _read(base / "intel_pstate" / "no_turbo"),
        "cpus": {
            str(n): {
                "governor": _read(base / f"cpu{n}" / "cpufreq" / "scaling_governor"),
                "energy_preference": _read(
                    base / f"cpu{n}" / "cpufreq" / "energy_performance_preference"
                ),
                "max_khz": _read(base / f"cpu{n}" / "cpufreq" / "cpuinfo_max_freq"),
                "thread_siblings": _read(base / f"cpu{n}" / "topology" / "thread_siblings_list"),
            }
            for n in cpus or [0]
        },
    }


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
    parser.add_argument(
        "--server-cpus", type=_cpus_argument, help="Pin the server, for example 0."
    )
    parser.add_argument(
        "--client-cpus", type=_cpus_argument, help="Pin the client, for example 2."
    )
    parser.add_argument(
        "--note",
        help="Recorded in the metadata, which gets published: for settings that this "
        "script cannot read, such as the Windows power plan.",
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

    # Restored after the run, so a variable left in the environment cannot pin it.
    normal = {
        name: value for name, value in os.environ.items()
        if name not in (*CPU_VARIABLES.values(), "PQC_HEALTH_INTERVAL")
    } | {"PQC_REVISION": built}
    pinned = {"gateway": options.server_cpus, "client": options.client_cpus}
    measuring = normal | {"PQC_HEALTH_INTERVAL": HEALTH_INTERVAL} | {
        CPU_VARIABLES[service]: cpus for service, cpus in pinned.items() if cpus
    }

    running = (output(*COMPOSE, "ps", "--status", "running", "--services") or "").split()
    stopped = [service for service in IDLE if service in running]
    keep = False  # Leave the containers as they are, with the results in them.
    try:
        if stopped and subprocess.run([*COMPOSE, "stop", *stopped], check=False).returncode:
            return fail(f"could not stop {', '.join(stopped)}")
        # The build is cached, so this is quick when the running lab is up to date.
        up = subprocess.run(
            [*COMPOSE, "up", "--build", "-d", "--wait", *SERVICES], check=False, env=measuring
        )
        if up.returncode:
            return fail("the lab did not start")
        containers = {service: running_container(service) for service in SERVICES}
        for service, found in containers.items():
            if found is None or found[1] != built:
                return fail(f"{service} does not run revision {built}: {found}")
            if found[2] != (pinned[service] or ""):
                return fail(f"{service} is not pinned as asked: {found[2]!r}")
        status, keep = measure(options, passed, arguments, revision, changes, containers, stopped)
        return status
    finally:
        if not keep:
            subprocess.run(
                [*COMPOSE, "up", "-d", "--no-build", "--wait", *SERVICES], check=False, env=normal
            )
        if stopped:
            subprocess.run([*COMPOSE, "start", *stopped], check=False, env=normal)


def measure(options, passed, arguments, revision, changes, containers, stopped):
    """Run ``bench`` in the prepared lab. Return the exit code and whether it must be kept."""
    built = containers["gateway"][1]
    others = output("docker", "ps", "-q")

    server_hash = output(*COMPOSE, "exec", "-T", "gateway", "sha256sum", "/opt/ossl/bin/tlsbench")
    info = {
        "git_revision": revision,
        "git_uncommitted_changes": None if changes is None else bool(changes),
        "image_revision": built,
        "image_ids": {SERVICES[service]: found[0] for service, found in containers.items()},
        "pinned_cpus": {
            "server": options.server_cpus, "client": options.client_cpus,
        },
        "power": power_settings(
            cpu_list(",".join(filter(None, (options.server_cpus, options.client_cpus))))
            if options.server_cpus or options.client_cpus else []
        ),
        "healthcheck_interval": HEALTH_INTERVAL,
        "stopped_services": stopped,
        "other_running_containers": None if others is None else len(others.split()) - 2,
        "note": options.note,
        "server_tlsbench_sha256": server_hash.split()[0] if server_hash else None,
        "docker_version": output("docker", "version", "--format", "{{.Server.Version}}"),
        "compose_version": output("docker", "compose", "version", "--short"),
        "os": platform.platform(),
        "command": ["run_benchmark.py", *arguments],
    }
    # A directory in the client container, not on this machine.
    remote = f"/tmp/pqc-results/{datetime.now(UTC):%Y%m%dT%H%M%S%f}"  # nosec B108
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
    else:
        print(f"run_benchmark: the results are still in client:{remote}", file=sys.stderr)
    return bench.returncode or copy.returncode, copy.returncode != 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
