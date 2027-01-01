"""Check the benchmark's order, rows and failure handling without a lab."""

import csv
import json
import sys
from pathlib import Path

import pytest

from pqc_gateway import bench
from pqc_gateway.check import GROUPS
from pqc_gateway.cli import build_parser

# A different value for each metric, so that a swapped column is seen.
MEASUREMENT = {
    "handshake_ms": 1.5,
    "bytes_client_to_server": 100,
    "bytes_server_to_client": 2000,
    "bytes_total": 2100,
    "client_cpu_ms": 0.75,
    "server_cpu_ms": 0.25,
    "cpu_total_ms": 1.0,
}

# Stands in for `tlsbench worker` when every attempt succeeds. The group named in
# place of FLAGGED never gets a server report.
GOOD_WORKER = f"""
import json, sys
for line in sys.stdin:
    group = line.strip()
    issue = "no server report" if group == FLAGGED else None
    print(json.dumps({MEASUREMENT!r} | {{"group_negotiated": group.upper(), "success": True,
          "failure_reason": None, "hello_retry_request": False, "measurement_issue": issue}}),
          flush=True)
"""

# Stands in for `tlsbench worker`: answers, rejects x448 and dies on p384_hqc3.
FAKE_WORKER = """
import json, sys
for line in sys.stdin:
    group = line.strip()
    if group == "p384_hqc3":
        sys.exit(1)
    ok = group != "x448"
    print(json.dumps({"group_negotiated": group if ok else None, "success": ok,
                      "failure_reason": None if ok else "rejected",
                      "handshake_ms": 1.5 if ok else None, "hello_retry_request": False,
                      "measurement_issue": None}), flush=True)
"""


def test_each_block_holds_every_group_once_after_the_warmups() -> None:
    attempts = bench.schedule(GROUPS, warmups=2, reps=3, seed=7)
    assert [a["attempt_index"] for a in attempts] == list(range(1, 81))
    for block in range(1, 6):
        rows = [a for a in attempts if a["block"] == block]
        assert sorted(a["condition"] for a in rows) == sorted(GROUPS)
        assert {a["warmup"] for a in rows} == {block <= 2}
        assert {a["rep"] for a in rows} == {block if block <= 2 else block - 2}
    assert attempts == bench.schedule(GROUPS, 2, 3, seed=7)
    assert attempts != bench.schedule(GROUPS, 2, 3, seed=8)


def test_families_follow_the_methodology_table() -> None:
    assert bench.FAMILIES["x25519_hqc1"] == "X25519"
    assert bench.FAMILIES["x448"] == "X448"
    assert bench.FAMILIES["p384_bikel3"] == "P-384"
    assert bench.FAMILIES["p521_hqc5"] == "P-521"


def test_run_keeps_every_attempt_including_failures(tmp_path: Path) -> None:
    args = build_parser().parse_args(
        ["bench", "--reps", "2", "--warmups", "1", "--seed", "3", "--out", str(tmp_path),
         "--host-info", '{"git_revision": "abc"}']
    )
    worker = bench.Worker([sys.executable, "-c", FAKE_WORKER], timeout=30)
    # Two groups never gave a valid measurement: the run is kept, but it failed.
    assert bench.run(args, worker) == 1

    [data] = tmp_path.glob("*.csv")
    with data.open(newline="", encoding="utf-8") as lines:
        rows = list(csv.DictReader(lines))
    assert list(rows[0]) == list(bench.FIELDS)
    assert len(rows) == 3 * len(GROUPS)
    rejected = [r for r in rows if r["condition"] == "x448"]
    assert [(r["success"], r["failure_reason"], r["handshake_ms"]) for r in rejected] == [
        ("false", "rejected", "")
    ] * 3
    died = [i for i, r in enumerate(rows) if r["condition"] == "p384_hqc3"]
    assert {rows[i]["failure_reason"] for i in died} == {"tlsbench worker: no valid reply"}
    # The process is new after a death, and that attempt is marked.
    for i in died:
        if i + 1 < len(rows):
            assert "restarted" in rows[i + 1]["measurement_issue"]

    [meta] = tmp_path.glob("*.meta.json")
    metadata = json.loads(meta.read_text(encoding="utf-8"))
    assert metadata["completed"] is True
    assert metadata["seed"] == 3
    assert metadata["host"] == {"git_revision": "abc"}
    assert metadata["measured_failures"] == 4
    assert metadata["groups_without_valid_measurements"] == ["x448", "p384_hqc3"]


def _run(tmp_path: Path, script: str, *options: str) -> tuple[int, list[dict], dict]:
    args = build_parser().parse_args(
        ["bench", "--reps", "2", "--warmups", "1", "--seed", "3", "--out", str(tmp_path), *options]
    )
    status = bench.run(args, bench.Worker([sys.executable, "-c", script], timeout=30))
    [data], [meta] = tmp_path.glob("*.csv"), tmp_path.glob("*.meta.json")
    with data.open(newline="", encoding="utf-8") as lines:
        return status, list(csv.DictReader(lines)), json.loads(meta.read_text(encoding="utf-8"))


def test_every_column_holds_the_value_that_was_measured(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bench, "providers", lambda groups: {g: f"provider of {g}" for g in groups})
    status, rows, metadata = _run(tmp_path, GOOD_WORKER.replace("FLAGGED", "None"))
    assert status == 0
    assert len(rows) == 3 * len(GROUPS)
    for row, attempt in zip(rows, bench.schedule(GROUPS, 1, 2, seed=3), strict=True):
        group = attempt["condition"]
        assert row.pop("timestamp_utc").startswith("20")
        assert row == {
            "run_id": metadata["run_id"],
            **{name: str(attempt[name]) for name in ("attempt_index", "block", "rep")},
            "warmup": str(attempt["warmup"]).lower(),
            "condition": group,
            "family": bench.FAMILIES[group],
            "provider": f"provider of {group}",
            "profile": "comparison",
            "group_offered": group,
            "group_expected": group,
            "group_negotiated": group.upper(),
            **{name: str(value) for name, value in MEASUREMENT.items()},
            "success": "true",
            "failure_reason": "",
            "hello_retry_request": "false",
            "measurement_issue": "",
        }
    assert metadata["measured_attempts"] == 2 * len(GROUPS)
    assert metadata["measured_failures"] == metadata["measured_with_issues"] == 0
    assert metadata["groups_without_valid_measurements"] == []


def test_flagged_measurements_are_counted_and_are_not_valid(tmp_path: Path) -> None:
    status, _, metadata = _run(tmp_path, GOOD_WORKER.replace("FLAGGED", "'x448'"))
    assert status == 1
    assert (metadata["measured_failures"], metadata["measured_with_issues"]) == (0, 2)
    assert metadata["groups_without_valid_measurements"] == ["x448"]


def test_an_interrupted_run_keeps_its_metadata_and_rows(tmp_path: Path) -> None:
    class Interrupted(bench.Worker):
        made = 0

        def attempt(self, group: str) -> dict:
            if self.made == 3:
                raise KeyboardInterrupt
            self.made += 1
            return {"success": True}

    args = build_parser().parse_args(["bench", "--seed", "3", "--out", str(tmp_path)])
    with pytest.raises(KeyboardInterrupt):
        bench.run(args, Interrupted([]))
    [meta], [data] = tmp_path.glob("*.meta.json"), tmp_path.glob("*.csv")
    metadata = json.loads(meta.read_text(encoding="utf-8"))
    assert metadata["completed"] is False
    assert metadata["seed"] == 3
    assert len(data.read_text(encoding="utf-8").splitlines()) == 1 + 3


def test_a_worker_that_does_not_answer_fails_the_attempt_in_time() -> None:
    worker = bench.Worker([sys.executable, "-c", "import time; time.sleep(60)"], timeout=0.2)
    assert worker.attempt("x25519") == {
        "success": False, "failure_reason": "tlsbench worker: no reply in time",
    }
    assert worker.process is None


@pytest.mark.parametrize("option", [["--reps", "0"], ["--warmups", "-1"], ["--host-info", "{"]])
def test_invalid_options_write_nothing(tmp_path: Path, option: list[str]) -> None:
    args = build_parser().parse_args(["bench", "--out", str(tmp_path / "out"), *option])
    assert bench.run(args) == 2
    assert not (tmp_path / "out").exists()


def test_a_group_openssl_has_on_its_own_comes_from_the_default_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(bench, "_output", lambda *command, env: "X25519:X25519MLKEM768")
    assert bench.providers(("x25519", "X25519MLKEM768", "x448_mlkem768")) == {
        "x25519": "default", "X25519MLKEM768": "default", "x448_mlkem768": "oqsprovider",
    }
    monkeypatch.setattr(bench, "_output", lambda *command, env: None)
    assert bench.providers(("x25519",)) == {"x25519": "unknown"}
