"""Check the benchmark's order, rows and failure handling without a lab."""

import csv
import json
import sys
from pathlib import Path

from pqc_gateway import bench
from pqc_gateway.check import GROUPS
from pqc_gateway.cli import build_parser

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
    assert bench.run(args, worker) == 0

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
