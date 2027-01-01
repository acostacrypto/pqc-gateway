"""Check the analysis against a small run whose statistics are known."""

import csv
import importlib.util
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from pqc_gateway import bench
from pqc_gateway.check import GROUPS

SCRIPT = Path(__file__).resolve().parents[2] / "benchmarks" / "scripts" / "analyze.py"
spec = importlib.util.spec_from_file_location("analyze", SCRIPT)
analyze = importlib.util.module_from_spec(spec)
spec.loader.exec_module(analyze)


def _row(condition: str, value: float, **changes: str) -> dict:
    row = dict.fromkeys(bench.FIELDS, "")
    row |= {
        "condition": condition,
        "family": bench.FAMILIES[condition],
        "provider": "default",
        "warmup": "false",
        "success": "true",
    }
    row |= {metric: str(value) for metric in analyze.METRICS}
    return row | changes


def _rows() -> list[dict]:
    rows = [_row("x25519", v) for v in (1, 2, 3, 4, 5)]
    rows += [_row("X25519MLKEM768", v) for v in (2, 4, 6, 8, 10)]
    # Neither a warm-up, a failure nor a flagged measurement may move the median.
    rows.append(_row("x25519", 1000, warmup="true"))
    rows.append(_row("x25519", 1000, success="false", failure_reason="timeout"))
    rows.append(_row("x25519", 1000, measurement_issue="no server report"))
    return rows


def test_medians_quartiles_and_outcomes() -> None:
    classical, hybrid = analyze.summarise(_rows())
    assert classical["condition"] == "x25519"
    assert (classical["attempts"], classical["successes"]) == (7, 6)
    assert classical["excluded_measurements"] == 1
    assert classical["failure_reasons"] == "timeout"
    assert classical["handshake_ms_n"] == 5
    assert (classical["handshake_ms_median"], classical["handshake_ms_iqr"]) == (3, 2)
    assert classical["handshake_ms_diff"] is None
    assert (hybrid["handshake_ms_diff"], hybrid["handshake_ms_ratio"]) == (3, 2)


def test_a_condition_without_successes_has_no_values() -> None:
    rows = [_row("x448", 1), _row("x448_hqc3", 1, success="false")]
    hybrid = analyze.summarise(rows)[1]
    assert hybrid["success_rate"] == 0
    assert hybrid["bytes_total_median"] is None and hybrid["bytes_total_diff"] is None
    assert "no data" in analyze.chart(analyze.summarise(rows))


def test_every_group_has_a_kind_and_hybrids_a_category() -> None:
    kinds = [analyze.kind(group) for group in GROUPS]
    assert kinds == ["Classical", "ML-KEM", "BIKE", "HQC"] * 4
    for group, name in zip(GROUPS, kinds, strict=True):
        assert bool(analyze.nist_category(group)) == (name != "Classical")


def test_an_unknown_group_is_not_taken_for_a_classical_one() -> None:
    with pytest.raises(ValueError, match="prime256v1"):
        analyze.kind("prime256v1")


def test_outputs_are_written_and_reproducible(tmp_path: Path) -> None:
    data = tmp_path / "run.csv"
    with data.open("w", newline="", encoding="utf-8") as target:
        writer = csv.DictWriter(target, bench.FIELDS)
        writer.writeheader()
        writer.writerows(_rows())

    contents = []
    for name in ("first", "second"):
        assert analyze.main([str(data), "--out", str(tmp_path / name)]) == 0
        contents.append(
            [(tmp_path / name / f).read_bytes()
             for f in ("summary.csv", "report.md", "chart.svg")]
        )
    assert contents[0] == contents[1]
    ET.fromstring(contents[0][2])
    assert b"No metadata file" in contents[0][1]


def test_a_group_without_valid_measurements_fails_but_is_reported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data = tmp_path / "run.csv"
    with data.open("w", newline="", encoding="utf-8") as target:
        writer = csv.DictWriter(target, bench.FIELDS)
        writer.writeheader()
        writer.writerows([_row("x448", 1), _row("x448_hqc3", 1, success="false")])
    assert analyze.main([str(data)]) == 1
    assert "x448_hqc3" in capsys.readouterr().err
    assert (tmp_path / "run.analysis" / "report.md").is_file()


def test_a_run_says_when_its_images_were_not_checked() -> None:
    def note(host: dict) -> bool:
        return any("images were built" in text for text in analyze.limits([], {"host": host}))

    assert note({"git_revision": "abc"})
    assert not note({"git_revision": "abc", "image_revision": "abc"})
