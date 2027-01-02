"""Check the analysis against small runs whose statistics are known."""

import csv
import importlib.util
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from pqc_gateway import bench
from pqc_gateway.check import GROUPS

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "benchmarks" / "scripts" / "analyze.py"
spec = importlib.util.spec_from_file_location("analyze", SCRIPT)
analyze = importlib.util.module_from_spec(spec)
spec.loader.exec_module(analyze)

# Each metric is the row's value times its own factor, so that reading a wrong
# column changes the result.
SCALE = {metric: 10**i for i, metric in enumerate(analyze.METRICS)}


def _row(condition: str, value: float, block: int = 1, **changes: str) -> dict:
    row = dict.fromkeys(bench.FIELDS, "")
    row |= {
        "block": str(block),
        "condition": condition,
        "family": bench.FAMILIES[condition],
        "provider": "default",
        "warmup": "false",
        "success": "true",
    }
    row |= {metric: str(value * scale) for metric, scale in SCALE.items()}
    return row | changes


def _rows() -> list[dict]:
    rows = [_row("x25519", v, block=v) for v in (1, 2, 3, 4, 5)]
    rows += [_row("X25519MLKEM768", v, block=v // 2) for v in (2, 4, 6, 8, 10)]
    # Neither a warm-up, a failure nor a flagged measurement may move the median.
    rows.append(_row("x25519", 1000, block=0, warmup="true"))
    rows.append(_row("x25519", 1000, block=6, success="false", failure_reason="timeout"))
    rows.append(_row("x25519", 1000, block=7, measurement_issue="no server report"))
    return rows


def _write(path: Path, rows: list[dict], metadata: dict | None = None) -> Path:
    with path.open("w", newline="", encoding="utf-8") as target:
        writer = csv.DictWriter(target, bench.FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    if metadata is not None:
        path.with_name(f"{path.stem}.meta.json").write_text(json.dumps(metadata))
    return path


def test_medians_quartiles_and_outcomes() -> None:
    classical, hybrid = analyze.summarise(_rows())
    assert classical["condition"] == "x25519"
    assert (classical["attempts"], classical["successes"]) == (7, 6)
    assert classical["excluded_measurements"] == 1
    assert classical["failure_reasons"] == "timeout"
    for metric, scale in SCALE.items():
        assert classical[f"{metric}_n"] == 5
        assert classical[f"{metric}_median"] == 3 * scale
        assert classical[f"{metric}_iqr"] == 2 * scale
        assert classical[f"{metric}_diff"] is None
        assert classical[f"{metric}_pairs"] == 0
        assert (hybrid[f"{metric}_diff"], hybrid[f"{metric}_ratio"]) == (3 * scale, 2)
        # Block by block the hybrid is 1, 2, 3, 4 and 5 above the classical group.
        assert hybrid[f"{metric}_pairs"] == 5
        assert hybrid[f"{metric}_paired_diff"] == 3 * scale
        assert hybrid[f"{metric}_pairs_positive"] == 5


def test_the_difference_is_paired_within_each_block() -> None:
    # The hybrid is always 1 above its block's classical value, but the two
    # medians are 100 apart, because one classical attempt is missing.
    rows = [_row("x448", v, block=i) for i, v in enumerate((10, 100, 200, 300), 1)]
    rows += [_row("x448_hqc3", v, block=i) for i, v in ((1, 11), (3, 201), (4, 301))]
    rows.append(_row("x448_hqc3", 1, block=2, success="false"))
    hybrid = analyze.summarise(rows)[1]
    assert hybrid["handshake_ms_pairs"] == 3
    assert hybrid["handshake_ms_paired_diff"] == 1
    assert (hybrid["handshake_ms_paired_low"], hybrid["handshake_ms_paired_high"]) == (1, 1)
    assert hybrid["handshake_ms_diff"] == 201 - 150


def test_the_interval_is_reproducible_and_holds_the_median(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The interval of a median barely moves between seeds, so check the seed itself.
    seeds = []
    source = analyze.random.Random
    monkeypatch.setattr(analyze.random, "Random", lambda *args: seeds.append(args) or source(*args))
    reference = {str(i): 0.0 for i in range(50)}
    values = {str(i): float(i) for i in range(50)}
    first = analyze.paired(values, reference, "seed")
    assert first == analyze.paired(values, reference, "seed")
    pairs, difference, low, high, positive = first
    assert (pairs, difference, positive) == (50, 24.5, 49)
    assert 0 < low < difference < high < 49
    assert seeds == [(f"{analyze.BOOTSTRAP_SEED}:seed",)] * 2
    assert analyze.paired(values, reference, None)[2:4] == (None, None)
    assert analyze.paired(values, {}, "seed") == (0, None, None, None, 0)


def test_variability_of_the_elapsed_time() -> None:
    times = [1.0] * 4 + [1.2] * 4 + [3.0, 1.0]
    sizes = [100, 102, 101, 100, 100, 100, 100, 100, 100, 103]
    rows = [
        _row("x25519", value, block=i + 1, bytes_total=str(size), cpu_total_ms=str(value * 2))
        for i, (value, size) in enumerate(zip(times, sizes, strict=True))
    ]
    # A flagged attempt is not part of the spread either.
    rows.append(_row("x25519", 1000, block=11, measurement_issue="no server report"))
    [entry] = analyze.summarise(rows)
    # Median 1.1: only 3.0 is above 1.4 times it.
    assert entry["slow_share"] == 0.1
    assert entry["slow_typical"] == pytest.approx(3.0 / 1.1)
    # First half 1, 1, 1, 1, 1.2; second half 1.2, 1.2, 1.2, 3, 1.
    assert entry["drift"] == pytest.approx(1.2 / 1.0)
    assert entry["cpu_over_elapsed"] == pytest.approx(2.0)
    assert entry["bytes_total_range"] == 3


def test_a_condition_without_successes_has_no_values() -> None:
    rows = [_row("x448", 1), _row("x448_hqc3", 1, success="false")]
    hybrid = analyze.summarise(rows)[1]
    assert hybrid["success_rate"] == 0
    assert hybrid["bytes_total_median"] is None and hybrid["bytes_total_diff"] is None
    assert hybrid["bytes_total_paired_diff"] is None and hybrid["drift"] is None
    assert "no data" in analyze.chart(analyze.summarise(rows))


def test_every_group_has_a_kind_and_the_right_category() -> None:
    assert [analyze.kind(group) for group in GROUPS] == ["Classical", "ML-KEM", "BIKE", "HQC"] * 4
    categories = [analyze.nist_category(group) for group in GROUPS]
    assert categories == [
        "", "3", "1", "1",
        "", "3", "3", "3",
        "", "3", "3", "3",
        "", "5", "5", "5",
    ]


def test_an_unknown_group_is_not_taken_for_a_classical_one() -> None:
    with pytest.raises(ValueError, match="prime256v1"):
        analyze.kind("prime256v1")


def test_chart_bars_are_proportional_to_the_medians() -> None:
    chart = analyze.chart(analyze.summarise(_rows()))
    widths = [
        float(width) for width in re.findall(r'<rect x="\d+" y="\d+" width="([\d.]+)" height="14"',
                                             chart)
    ]
    # Two bars per panel, the hybrid's median twice the classical one.
    assert len(widths) == 2 * len(analyze.CHART_METRICS)
    for classical, hybrid in zip(widths[::2], widths[1::2], strict=True):
        assert hybrid == pytest.approx(2 * classical, abs=0.1)
    ET.fromstring(chart)


def _metadata(**changes: object) -> dict:
    metadata = {
        "completed": True,
        "reps_per_condition": 100,
        "warmups_per_condition": 5,
        "host": {"git_revision": "abc", "image_revision": "abc", "git_uncommitted_changes": False},
    }
    return metadata | changes


@pytest.mark.parametrize(
    ("metadata", "warning"),
    [
        (_metadata(completed=False), "did not complete"),
        (_metadata(reps_per_condition=99), "Pilot"),
        (_metadata(warmups_per_condition=4), "Pilot"),
        (_metadata(host={}), "No Git revision"),
        (
            _metadata(host={"git_revision": "a", "image_revision": "a",
                            "git_uncommitted_changes": True}),
            "uncommitted changes",
        ),
        (_metadata(host={"git_revision": "a"}), "images were built"),
        ({}, "No metadata file"),
    ],
)
def test_each_limit_of_a_run_is_stated(metadata: dict, warning: str) -> None:
    assert any(warning in note for note in analyze.limits([], metadata))
    assert not any(warning in note for note in analyze.limits([], _metadata()))


@pytest.mark.parametrize(
    ("protocol", "reps", "pilot"),
    [("2", 100, False), ("3", 999, True), ("3", 1000, False)],
)
def test_a_reference_run_needs_more_attempts_since_protocol_3(
    protocol: str, reps: int, pilot: bool
) -> None:
    metadata = _metadata(protocol_version=protocol, reps_per_condition=reps)
    assert any("Pilot" in note for note in analyze.limits([], metadata)) is pilot


def _host(**changes: object) -> dict:
    quiet = {
        "pinned_cpus": {"server": "0", "client": "2"},
        "power": {"on_ac_power": True, "cpus": {"0": {"governor": "performance"}}},
        "other_running_containers": 0,
        "note": None,
    }
    return quiet | changes


@pytest.mark.parametrize(
    ("host", "warning"),
    [
        (_host(pinned_cpus={"server": "0", "client": None}), "not both pinned"),
        (
            _host(power={"on_ac_power": True, "cpus": {"0": {"governor": None}}}),
            "governor could not be read",
        ),
        (_host(power={"cpus": {"0": {"governor": "performance"}}}), "on AC power could not"),
        (_host(power={"cpus": {"0": {"governor": "powersave"}}}), "governor: powersave"),
        (_host(power={"on_ac_power": False, "cpus": {}}), "on battery"),
        (_host(other_running_containers=2), "2 other containers"),
        (_host(note="Windows: balanced"), "Windows: balanced"),
    ],
)
def test_each_condition_of_the_machine_is_stated(host: dict, warning: str) -> None:
    assert analyze.conditions(_host()) == []
    assert analyze.conditions({}) == []  # Runs made before they were recorded.
    assert any(warning in note for note in analyze.conditions(host))
    assert any(warning in note for note in analyze.limits([], _metadata(host=host)))


def test_only_what_was_not_read_is_called_unknown() -> None:
    # WSL2 tells whether there is AC power, but not the governor.
    notes = analyze.conditions(
        _host(power={"on_ac_power": True, "cpus": {"0": {"governor": None}}})
    )
    assert notes == ["The CPU governor could not be read from this host."]


def test_the_report_names_the_pinned_cpus() -> None:
    summary = analyze.summarise(_rows())
    assert "Pinned CPUs: server 0, client 2" in analyze.report("r", summary, {"host": _host()})
    assert "Pinned CPUs" not in analyze.report("r", summary, {"host": {}})


def test_failed_attempts_are_named_among_the_limits() -> None:
    summary = analyze.summarise(_rows())
    assert any("Some attempts failed" in note for note in analyze.limits(summary, _metadata()))


def test_outputs_are_written_and_reproducible(tmp_path: Path) -> None:
    data = _write(tmp_path / "run.csv", _rows())
    names = ("summary.csv", "report.md", "chart.svg", "repeatability.md")
    contents = []
    for out in (tmp_path / "first", tmp_path / "second"):
        assert analyze.main([str(data), "--out", str(out), "--compare", str(data)]) == 0
        contents.append([(out / name).read_bytes() for name in names])
    assert contents[0] == contents[1]
    summary, report, chart, repeatability = contents[0]
    assert b"\r" not in summary
    assert b"No metadata file" in report
    assert b"+3.00" in report  # The paired difference of the elapsed time.
    ET.fromstring(chart)
    assert b"Ranking of the groups by median elapsed time: same" in repeatability


def test_two_runs_are_compared(tmp_path: Path) -> None:
    first = _write(tmp_path / "a.csv", _rows(), {"load_average_start": [0.5]})
    slower = [
        row | {"handshake_ms": str(float(row["handshake_ms"]) * 1.5)} for row in _rows()
    ]
    second = _write(tmp_path / "b.csv", slower, {"load_average_start": [1.5]})
    assert analyze.main([str(first), "--compare", str(second), "--out", str(tmp_path / "o")]) == 0
    text = (tmp_path / "o" / "repeatability.md").read_text(encoding="utf-8")
    assert "elapsed time changed between +50.0% and +50.0%" in text
    assert "CPU time changed between +0.0% and +0.0%" in text
    assert "grew in 2 of 2 groups" in text
    assert "0.50 and 1.50" in text
    assert "| `X25519MLKEM768` | 6.00 | 9.00 | +50.0% | 2.00× | 2.00× | +3.00 | +4.50 |" in text


def test_runs_of_different_groups_are_not_compared(tmp_path: Path) -> None:
    first = analyze.summarise(_rows())
    second = analyze.summarise([_row("x448", 1)])
    with pytest.raises(ValueError, match="same groups"):
        analyze.repeatability(["a", "b"], [first, second], [{}, {}])


def _run_metadata(day: int, **host: object) -> dict:
    return _metadata(
        started_utc=f"2027-01-0{day}T10:00:00Z",
        load_average_start=[day / 10],
        host={"git_revision": "abcdef012345", "pinned_cpus": {"server": "0", "client": "2"}} | host,
    )


def _runs(tmp_path: Path, metadata: list[dict], factors: tuple = (1.0, 1.5, 2.0)) -> list[str]:
    paths = []
    for i, (meta, factor) in enumerate(zip(metadata, factors, strict=True), 1):
        rows = [
            row | {"handshake_ms": str(float(row["handshake_ms"]) * factor)} for row in _rows()
        ]
        paths.append(str(_write(tmp_path / f"r{i}.csv", rows, meta)))
    return paths


def test_three_runs_are_compared(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    first, second, third = _runs(tmp_path, [_run_metadata(day) for day in (1, 2, 3)])
    out = tmp_path / "o"
    assert analyze.main([first, "--compare", second, third, "--out", str(out)]) == 0
    text = (out / "repeatability.md").read_text(encoding="utf-8")
    assert "# Repeatability across 3 runs" in text
    assert "| 3 | `r3` | 2027-01-03 | `abcdef0` | 11/12 | 0.30 |" in text
    assert "shows no difference between the runs" in text
    assert "elapsed time of a group over its smallest, across runs: between +100.0%" in text
    assert "CPU time of a group over its smallest, across runs: between +0.0% and +0.0%" in text
    assert "elapsed time with a 95 % interval above zero: 3 of 3" in text
    assert "| `X25519MLKEM768` | 6.00 | 9.00 | 12.00 | +100.0% |" in text
    assert "| `X25519MLKEM768` | +3.00 | +4.50 | +6.00 | +3.00 to +6.00 |" in text
    assert capsys.readouterr().err == ""


def test_what_differs_between_runs_is_said(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    metadata = [
        _run_metadata(1),
        _run_metadata(1, git_revision="fedcba"),
        _run_metadata(3, pinned_cpus={"server": "4", "client": "6"}),
    ]
    first, second, third = _runs(tmp_path, metadata)
    out = tmp_path / "o"
    # A repeated option adds runs too.
    arguments = [first, "--compare", second, "--compare", third, "--out", str(out)]
    assert analyze.main(arguments) == 0
    text = (out / "repeatability.md").read_text(encoding="utf-8")
    errors = capsys.readouterr().err
    for note in ("differ in Git revision", "differ in pinned CPUs", "same UTC day"):
        assert note in text and note in errors
    assert "differ in OpenSSL" not in text


def test_two_runs_say_what_differs_only_on_stderr(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    first = _write(tmp_path / "a.csv", _rows(), _run_metadata(1))
    second = _write(tmp_path / "b.csv", _rows())
    out = tmp_path / "o"
    assert analyze.main([str(first), "--compare", str(second), "--out", str(out)]) == 0
    assert "No metadata for b." in capsys.readouterr().err
    assert "metadata" not in (out / "repeatability.md").read_text(encoding="utf-8")


def test_a_group_without_valid_measurements_fails_but_is_reported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data = _write(tmp_path / "run.csv", [_row("x448", 1), _row("x448_hqc3", 1, success="false")])
    assert analyze.main([str(data)]) == 1
    assert "x448_hqc3" in capsys.readouterr().err
    assert (tmp_path / "run.analysis" / "report.md").is_file()


@pytest.mark.parametrize("broken", ["a.csv", "b.csv"])
def test_runs_are_not_compared_if_a_group_was_not_measured(
    broken: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paths = []
    for name in ("a.csv", "b.csv"):
        success = "false" if name == broken else "true"
        rows = [_row("x448", 1), _row("x448_hqc3", 2, success=success)]
        paths.append(str(_write(tmp_path / name, rows)))
    out = tmp_path / "o"
    assert analyze.main([paths[0], "--compare", paths[1], "--out", str(out)]) == 1
    assert f"no valid measurement for x448_hqc3 in {broken}" in capsys.readouterr().err
    assert (out / "report.md").is_file()
    assert not (out / "repeatability.md").exists()


def test_the_published_table_is_the_one_the_analysis_wrote() -> None:
    folder = ROOT / "docs" / "results" / "2026-12-29-reference-run"

    def table(name: str) -> list[str]:
        lines = (folder / name).read_text(encoding="utf-8").splitlines()
        start = next(i for i, line in enumerate(lines) if "vs classical [95 %]" in line)
        return lines[start : start + 2 + len(GROUPS)]

    assert table("README.md") == table("tables.md")
