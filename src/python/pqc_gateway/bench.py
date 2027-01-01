"""Run the comparison of ``docs/methodology.md`` with ``tlsbench worker``.

One long-lived client process makes every attempt, in blocks that hold each
group once in a seeded random order. Every attempt becomes a CSV row, failures
included.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import platform
import queue
import random
import shutil
import subprocess
import sys
import threading
from datetime import UTC, datetime
from pathlib import Path

from pqc_gateway import __version__
from pqc_gateway.check import GROUPS

PROTOCOL_VERSION = "1"
# GROUPS lists each family's classical group followed by its three hybrids.
FAMILIES = {group: ("X25519", "X448", "P-384", "P-521")[i // 4] for i, group in enumerate(GROUPS)}
# Longer than tlsbench's own 10 s socket timeouts.
REPLY_TIMEOUT = 45.0
MEASURED = (
    "group_negotiated",
    "handshake_ms",
    "bytes_client_to_server",
    "bytes_server_to_client",
    "bytes_total",
    "client_cpu_ms",
    "server_cpu_ms",
    "cpu_total_ms",
    "success",
    "failure_reason",
    "hello_retry_request",
    "measurement_issue",
)
FIELDS = (
    "run_id",
    "timestamp_utc",
    "attempt_index",
    "block",
    "rep",
    "warmup",
    "condition",
    "family",
    "provider",
    "profile",
    "group_offered",
    "group_expected",
    *MEASURED,
)


def schedule(groups: tuple[str, ...], warmups: int, reps: int, seed: int) -> list[dict]:
    """Return the attempts in execution order: warm-up blocks, then measured ones."""
    order = random.Random(seed)
    attempts = []
    for block in range(1, warmups + reps + 1):
        warmup = block <= warmups
        for group in order.sample(groups, len(groups)):
            attempts.append(
                {
                    "attempt_index": len(attempts) + 1,
                    "block": block,
                    "rep": block if warmup else block - warmups,
                    "warmup": warmup,
                    "condition": group,
                }
            )
    return attempts


class Worker:
    """The ``tlsbench worker`` process, restarted if it stops answering."""

    def __init__(self, command: list[str], timeout: float = REPLY_TIMEOUT):
        self.command = command
        self.timeout = timeout
        self.process: subprocess.Popen[str] | None = None
        self.replies: queue.Queue[str] = queue.Queue()
        self.restarted = False

    def _start(self) -> None:
        self.process = subprocess.Popen(
            self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1
        )
        replies: queue.Queue[str] = queue.Queue()
        stdout = self.process.stdout

        def read() -> None:
            for line in stdout:
                replies.put(line)
            replies.put("")

        threading.Thread(target=read, daemon=True).start()
        self.replies = replies

    def attempt(self, group: str) -> dict:
        """Make one attempt. A worker failure is returned as a failed attempt."""
        if self.process is None:
            self._start()
        cold, self.restarted = self.restarted, False
        try:
            self.process.stdin.write(group + "\n")
            self.process.stdin.flush()
            result = json.loads(self.replies.get(timeout=self.timeout))
        except (OSError, ValueError, queue.Empty) as error:
            self.close()
            self.restarted = True
            reason = "no reply in time" if isinstance(error, queue.Empty) else "no valid reply"
            return {"success": False, "failure_reason": f"tlsbench worker: {reason}"}
        if cold:
            issue = result.get("measurement_issue")
            note = "first attempt of a restarted client process"
            result["measurement_issue"] = f"{issue}; {note}" if issue else note
        return result

    def close(self) -> None:
        if self.process is not None:
            self.process.kill()
            self.process.communicate()
            self.process = None


def _output(*command: str, env: dict[str, str] | None = None) -> str | None:
    """Return a command's output, or ``None`` if it cannot be run."""
    try:
        return subprocess.run(
            command, capture_output=True, text=True, check=True, timeout=30, env=env
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def providers(groups: tuple[str, ...]) -> dict[str, str]:
    """Name the provider of each group: ``default`` if OpenSSL has it on its own."""
    listed = _output(
        "openssl", "list", "-tls-groups", "-tls1_3",
        env=os.environ | {"OPENSSL_CONF": os.devnull},
    )
    if listed is None:
        return {group: "unknown" for group in groups}
    native = {name.lower() for name in listed.split(":")}
    return {group: "default" if group.lower() in native else "oqsprovider" for group in groups}


def _first_line(path: str, prefix: str) -> str | None:
    try:
        with open(path, encoding="utf-8") as lines:
            return next(
                (line.split(":", 1)[1].strip() for line in lines if line.startswith(prefix)), None
            )
    except OSError:
        return None


def _environment() -> dict:
    tlsbench = shutil.which("tlsbench")
    return {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpu_model": _first_line("/proc/cpuinfo", "model name"),
        "cpu_count": os.cpu_count(),
        "memory_total": _first_line("/proc/meminfo", "MemTotal"),
        "python": platform.python_version(),
        "openssl_version": _output("openssl", "version"),
        "openssl_providers": _output("openssl", "list", "-providers"),
        "openssl_conf": os.environ.get("OPENSSL_CONF"),
        "liboqs_ref": os.environ.get("PQC_LIBOQS_REF"),
        "oqs_provider_ref": os.environ.get("PQC_OQS_PROVIDER_REF"),
        "oqs_provider_patch": "enable-x25519-bikel1 (ADR-0003)",
        "tlsbench_sha256": (
            hashlib.sha256(Path(tlsbench).read_bytes()).hexdigest() if tlsbench else None
        ),
    }


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def _load() -> list[float] | None:
    return list(os.getloadavg()) if hasattr(os, "getloadavg") else None


def run(args, worker: Worker | None = None) -> int:
    """Measure every group and write ``<run_id>.csv`` and ``<run_id>.meta.json``.

    Failed attempts are data and do not fail the run. It returns 1 if some group
    has no valid measurement at all, because the comparison is then incomplete.
    """
    if args.reps < 1 or args.warmups < 0:
        print("bench: --reps must be at least 1 and --warmups at least 0", file=sys.stderr)
        return 2
    try:
        host = json.loads(args.host_info)
    except ValueError:
        print("bench: --host-info is not valid JSON", file=sys.stderr)
        return 2

    seed = random.SystemRandom().randrange(2**32) if args.seed is None else args.seed
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%S.%fZ")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    data_path, meta_path = out / f"{run_id}.csv", out / f"{run_id}.meta.json"

    command = [
        "tlsbench", "worker", "--host", args.host, "--port", str(args.port),
        "--server-name", args.server_name, "--cafile", args.cafile,
    ]
    worker = worker or Worker(command)
    provider = providers(GROUPS)
    attempts = schedule(GROUPS, args.warmups, args.reps, seed)
    metadata = {
        "run_id": run_id,
        "protocol_version": PROTOCOL_VERSION,
        "harness_version": __version__,
        "started_utc": _now(),
        "completed": False,
        "conditions": list(GROUPS),
        "providers": provider,
        "profile": "comparison",
        "seed": seed,
        "order": "blocks of every condition once, shuffled with random.Random(seed)",
        "warmups_per_condition": args.warmups,
        "reps_per_condition": args.reps,
        "timeouts_s": {"tlsbench_socket": 10, "worker_reply": REPLY_TIMEOUT},
        "invalid_measurement_criteria": "measurement_issue is not empty",
        "worker_command": command,
        "topology": "client and server containers on the Compose bridge network",
        "environment": _environment(),
        "host": host,
        "load_average_start": _load(),
    }

    def save_metadata() -> None:
        meta_path.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")

    save_metadata()
    failed = invalid = 0
    valid = dict.fromkeys(GROUPS, 0)
    try:
        with data_path.open("w", newline="", encoding="utf-8") as data:
            writer = csv.DictWriter(data, FIELDS)
            writer.writeheader()
            for attempt in attempts:
                group = attempt["condition"]
                timestamp = _now()
                result = worker.attempt(group)
                row = {
                    **attempt,
                    "run_id": run_id,
                    "timestamp_utc": timestamp,
                    "family": FAMILIES[group],
                    "provider": provider[group],
                    "profile": "comparison",
                    "group_offered": group,
                    "group_expected": group,
                    **{name: result.get(name) for name in MEASURED},
                }
                writer.writerow(
                    {k: str(v).lower() if isinstance(v, bool) else v for k, v in row.items()}
                )
                data.flush()
                if not attempt["warmup"]:
                    failed += not result.get("success")
                    invalid += bool(result.get("measurement_issue"))
                    valid[group] += bool(
                        result.get("success") and not result.get("measurement_issue")
                    )
    finally:
        worker.close()

    metadata.update(
        completed=True,
        finished_utc=_now(),
        load_average_end=_load(),
        measured_attempts=args.reps * len(GROUPS),
        measured_failures=failed,
        measured_with_issues=invalid,
        groups_without_valid_measurements=[group for group, n in valid.items() if n == 0],
    )
    save_metadata()
    print(
        f"{metadata['measured_attempts']} measured attempts, {failed} failed, "
        f"{invalid} with measurement issues"
    )
    print(data_path)
    print(meta_path)
    if missing := metadata["groups_without_valid_measurements"]:
        print(f"bench: no valid measurement for {', '.join(missing)}", file=sys.stderr)
        return 1
    return 0
