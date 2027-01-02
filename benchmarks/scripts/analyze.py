#!/usr/bin/env python3
"""Summarise one benchmark run as docs/methodology.md defines it.

    python benchmarks/scripts/analyze.py [RUN.csv] [--out DIR] [--compare OTHER.csv ...]

Without RUN.csv, takes the newest run in benchmarks/results/. Writes
``summary.csv``, ``report.md`` and ``chart.svg`` to ``<RUN>.analysis/``, and
with ``--compare`` also ``repeatability.md``, and says on stderr what differs
between the conditions of the runs.
Needs only the standard library; the same input gives the same output.
"""

import argparse
import csv
import json
import random
import statistics
import sys
from html import escape
from pathlib import Path

RESULTS = Path(__file__).resolve().parents[1] / "results"
FAMILIES = ("X25519", "X448", "P-384", "P-521")
# Metric column in the run CSV -> (title, decimals).
METRICS = {
    "handshake_ms": ("Elapsed handshake time (ms)", 3),
    "client_cpu_ms": ("Client CPU time (ms)", 3),
    "server_cpu_ms": ("Server CPU time (ms)", 3),
    "cpu_total_ms": ("CPU time, both endpoints (ms)", 3),
    "bytes_client_to_server": ("TLS bytes, client to server", 0),
    "bytes_server_to_client": ("TLS bytes, server to client", 0),
    "bytes_total": ("TLS bytes, total", 0),
}
CHART_METRICS = ("handshake_ms", "cpu_total_ms", "bytes_total")
# Bootstrap interval of the median of the per-block differences (95 %).
RESAMPLES = 2000
BOOTSTRAP_SEED = 20261229
# An attempt slower than this many times its group's median counts as slow.
SLOW = 1.4
# Kind of group -> colour: fixed slots of a colour-blind-checked palette.
KINDS = {"Classical": "#257de0", "ML-KEM": "#f47230", "BIKE": "#00b894", "HQC": "#f2a600"}


def kind(group: str) -> str:
    name = group.lower()
    if name in ("x25519", "x448", "secp384r1", "secp521r1"):
        return "Classical"
    for found in ("ML-KEM", "BIKE", "HQC"):
        if found.replace("-", "").lower() in name:
            return found
    raise ValueError(f"unknown group: {group}")


def nist_category(group: str) -> str:
    """NIST security category of the post-quantum component; empty if none."""
    name = group.lower()
    levels = {
        "mlkem768": "3", "mlkem1024": "5",
        "bikel1": "1", "bikel3": "3", "bikel5": "5",
        "hqc1": "1", "hqc3": "3", "hqc5": "5",
    }
    return next((level for part, level in levels.items() if part in name), "")


def spread(values: list[float]) -> tuple[float, float, float]:
    """Return median, first quartile and third quartile."""
    if len(values) == 1:
        return values[0], values[0], values[0]
    q1, median, q3 = statistics.quantiles(values, n=4, method="inclusive")
    return median, q1, q3


def paired(
    values: dict[str, float], reference: dict[str, float], seed: str | None
) -> tuple[int, float | None, float | None, float | None, int]:
    """Compare two conditions within each block that has a valid value of both.

    Returns the number of pairs, the median difference, its 95 % percentile
    bootstrap interval (only with a ``seed``) and how many differences are
    positive. A block that misses either member is left out.
    """
    differences = [values[b] - reference[b] for b in values if b in reference]
    if not differences:
        return 0, None, None, None, 0
    low = high = None
    if seed is not None:
        source = random.Random(f"{BOOTSTRAP_SEED}:{seed}")
        medians = sorted(
            statistics.median(source.choices(differences, k=len(differences)))
            for _ in range(RESAMPLES)
        )
        low, high = medians[int(0.025 * RESAMPLES)], medians[int(0.975 * RESAMPLES) - 1]
    return (
        len(differences), statistics.median(differences), low, high,
        sum(difference > 0 for difference in differences),
    )


def variability(valid: list[dict], entry: dict) -> dict:
    """How the valid handshakes of one condition spread, in the order they were made."""
    times = [float(row["handshake_ms"]) for row in valid if row["handshake_ms"]]
    median, cpu = entry["handshake_ms_median"], entry["cpu_total_ms_median"]
    slow = [value / median for value in times if value > SLOW * median] if times else []
    half = len(times) // 2
    sizes = [float(row["bytes_total"]) for row in valid if row["bytes_total"]]
    return {
        "slow_share": len(slow) / len(times) if times else None,
        "slow_typical": statistics.median(slow) if slow else None,
        "drift": (
            statistics.median(times[half:]) / statistics.median(times[:half]) if half else None
        ),
        "cpu_over_elapsed": cpu / median if cpu is not None and median else None,
        "bytes_total_range": max(sizes) - min(sizes) if sizes else None,
    }


def summarise(rows: list[dict]) -> list[dict]:
    """One entry per condition, in family order, from the measured attempts.

    Failures and measurement issues are counted but give no metric values.
    """
    measured = [row for row in rows if row["warmup"] == "false"]
    conditions: dict[str, list[dict]] = {}
    for row in measured:
        conditions.setdefault(row["condition"], []).append(row)

    def order(name: str) -> tuple[int, int]:
        family = conditions[name][0]["family"]
        return FAMILIES.index(family), list(KINDS).index(kind(name))

    summary = []
    # Valid rows of each condition, in the order of their blocks.
    kept: dict[str, list[dict]] = {}
    for name in sorted(conditions, key=order):
        attempts = conditions[name]
        succeeded = [row for row in attempts if row["success"] == "true"]
        valid = [row for row in succeeded if not row["measurement_issue"]]
        valid.sort(key=lambda row: int(row["block"]))
        kept[name] = valid
        entry = {
            "condition": name,
            "family": attempts[0]["family"],
            "kind": kind(name),
            "nist_category": nist_category(name),
            "provider": attempts[0]["provider"],
            "attempts": len(attempts),
            "successes": len(succeeded),
            "success_rate": len(succeeded) / len(attempts),
            "excluded_measurements": len(succeeded) - len(valid),
            "failure_reasons": "; ".join(sorted({
                row["failure_reason"] for row in attempts if row["success"] != "true"
            })),
        }
        for metric in METRICS:
            values = [float(row[metric]) for row in valid if row[metric]]
            median, q1, q3 = spread(values) if values else (None, None, None)
            entry |= {
                f"{metric}_n": len(values),
                f"{metric}_median": median,
                f"{metric}_q1": q1,
                f"{metric}_q3": q3,
                f"{metric}_iqr": None if median is None else q3 - q1,
            }
        entry |= variability(valid, entry)
        summary.append(entry)

    # Each hybrid against the classical group of its family.
    classical = {e["family"]: e for e in summary if e["kind"] == "Classical"}
    for entry in summary:
        base = classical.get(entry["family"])
        for metric in METRICS:
            value = entry[f"{metric}_median"]
            reference = None if base is None else base[f"{metric}_median"]
            hybrid = entry is not base and value is not None and reference is not None
            entry[f"{metric}_diff"] = value - reference if hybrid else None
            entry[f"{metric}_ratio"] = value / reference if hybrid and reference else None
            pairs, difference, low, high, positive = 0, None, None, None, 0
            if base is not None and entry is not base:
                by_block = [
                    {row["block"]: float(row[metric]) for row in kept[name] if row[metric]}
                    for name in (entry["condition"], base["condition"])
                ]
                seed = f"{entry['condition']}:{metric}" if metric in CHART_METRICS else None
                pairs, difference, low, high, positive = paired(*by_block, seed)
            entry |= {
                f"{metric}_pairs": pairs,
                f"{metric}_paired_diff": difference,
                f"{metric}_paired_low": low,
                f"{metric}_paired_high": high,
                f"{metric}_pairs_positive": positive,
            }
    return summary


def number(value: float | None, decimals: int, signed: bool = False) -> str:
    if value is None:
        return "—"
    return f"{value:{'+' if signed else ''}.{decimals}f}"


def conditions(host: dict) -> list[str]:
    """Limits from the state of the machine. Runs before protocol 3 recorded none."""
    if "pinned_cpus" not in host:
        return []
    notes = []
    pinned, power = host["pinned_cpus"], host.get("power") or {}
    if not (pinned.get("server") and pinned.get("client")):
        notes.append("Server and client were not both pinned to CPUs.")
    governors = sorted({cpu.get("governor") or "" for cpu in power.get("cpus", {}).values()})
    if not any(governors):
        notes.append("The CPU governor could not be read from this host.")
    elif governors != ["performance"]:
        notes.append(f"CPU governor: {', '.join(filter(None, governors))}.")
    if power.get("on_ac_power") is None:
        notes.append("Whether the machine was on AC power could not be read from this host.")
    elif power["on_ac_power"] is False:
        notes.append("**The machine ran on battery.**")
    if host.get("other_running_containers"):
        notes.append(
            f"{host['other_running_containers']} other containers were running on the machine."
        )
    if host.get("note"):
        notes.append(f"Noted by whoever ran it: {host['note']}")
    return notes


def limits(summary: list[dict], metadata: dict) -> list[str]:
    """What restricts the reading of this run, from its metadata and data."""
    host = metadata.get("host", {})
    notes = []
    if not metadata:
        notes.append("No metadata file: the stack and machine of this run are unknown.")
    else:
        if not metadata.get("completed"):
            notes.append("**The run did not complete.**")
        # Protocol version 3 raised the sample of a reference run.
        reps = 1000 if str(metadata.get("protocol_version", "1")) >= "3" else 100
        if metadata.get("reps_per_condition", 0) < reps or metadata.get(
            "warmups_per_condition", 0
        ) < 5:
            notes.append(
                f"**Pilot:** fewer than {reps} measured or 5 warm-up attempts per group."
            )
        if not host.get("git_revision"):
            notes.append("No Git revision recorded: the code behind this run is unknown.")
        elif host.get("git_uncommitted_changes"):
            notes.append("**The checkout had uncommitted changes.**")
        if host.get("git_revision") and not host.get("image_revision"):
            notes.append(
                "The Git revision is that of the checkout. This run did not check that the "
                "images were built from it."
            )
        notes += conditions(host)
        load = metadata.get("load_average_start")
        if load:
            notes.append(
                f"One-minute load average at start: {load[0]:.2f} on "
                f"{metadata.get('environment', {}).get('cpu_count')} CPUs."
            )
    if any(e["successes"] < e["attempts"] for e in summary):
        notes.append("Some attempts failed; metrics describe only the successful ones.")
    notes += [
        "The interval of a paired difference is a bootstrap over blocks, which treats them "
        "as independent. It describes this run, not another day or machine.",
        "Differences between groups include differences between implementations (OpenSSL "
        "native code, liboqs portable code and liboqs code using CPU extensions).",
        "Families pair components of different nominal strength; compare the NIST category.",
        "`x25519_bikel1` runs on a patched `oqs-provider` (ADR-0003).",
        "Authentication is classical (ECDSA P-256) in every condition.",
        "One machine, containers on a local bridge network: no real network latency or loss.",
    ]
    return notes


def interval(entry: dict, metric: str, decimals: int) -> str:
    low, high = entry[f"{metric}_paired_low"], entry[f"{metric}_paired_high"]
    if low is None:
        return "—"
    return f"{number(low, decimals, signed=True)} to {number(high, decimals, signed=True)}"


def headline(summary: list[dict]) -> list[str]:
    """The table of the main results: medians and paired differences."""
    columns = (("handshake_ms", 2), ("cpu_total_ms", 2), ("bytes_total", 0))
    lines = [
        "| Family | Group | Handshake ms | vs classical [95 %] | CPU ms (both) "
        "| vs classical [95 %] | TLS bytes | vs classical |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for e in summary:
        cells = [e["family"], f"`{e['condition']}`"]
        for metric, decimals in columns:
            difference = e[f"{metric}_paired_diff"]
            low, high = e[f"{metric}_paired_low"], e[f"{metric}_paired_high"]
            ratio = e[f"{metric}_ratio"]
            cells.append(number(e[f"{metric}_median"], decimals))
            if difference is None:
                cells.append("—")
                continue
            text = number(difference, decimals, signed=True)
            if metric != "bytes_total":
                text += f" [{number(low, decimals)}, {number(high, decimals)}]"
            if ratio is not None:
                text += f" ({ratio:.2f}×)"
            cells.append(text)
        lines.append(f"| {' | '.join(cells)} |")
    return lines


def report(run: str, summary: list[dict], metadata: dict) -> str:
    environment, host = metadata.get("environment", {}), metadata.get("host", {})
    lines = [f"# Benchmark run `{run}`", ""]
    for label, value in (
        ("Git revision", host.get("git_revision")),
        ("OpenSSL", environment.get("openssl_version")),
        ("CPU", environment.get("cpu_model")),
        ("Platform", environment.get("platform")),
        ("Docker", host.get("docker_version")),
        ("Order seed", metadata.get("seed")),
        *(
            [(
                "Pinned CPUs",
                f"server {host['pinned_cpus']['server'] or 'no'}, "
                f"client {host['pinned_cpus']['client'] or 'no'}",
            )]
            if "pinned_cpus" in host else []
        ),
    ):
        lines.append(f"- {label}: {value if value is not None else 'not recorded'}")
    lines += ["", "![Medians by group](chart.svg)", "", "## Main results", ""]
    lines += [
        "Differences are the median of the per-block differences between a hybrid and the "
        "classical group of its family. The ratio compares the two medians.",
        "",
    ]
    lines += headline(summary)
    lines += ["", "## Connection outcomes", ""]
    lines += [
        "| Family | Group | NIST category | Provider | Success | Excluded measurements |",
        "|---|---|---|---|---|---|",
    ]
    lines += [
        f"| {e['family']} | `{e['condition']}` | {e['nist_category'] or '—'} | {e['provider']} "
        f"| {e['successes']}/{e['attempts']} ({e['success_rate']:.0%}) "
        f"| {e['excluded_measurements']} |"
        for e in summary
    ]
    failed = [e for e in summary if e["failure_reasons"]]
    if failed:
        lines += ["", "Failure reasons:", ""]
        lines += [f"- `{e['condition']}`: {e['failure_reasons']}" for e in failed]
    for metric, (title, decimals) in METRICS.items():
        lines += [
            "", f"## {title}", "",
            "| Family | Group | n | Median | IQR | Paired difference | 95 % interval | Pairs "
            "| Difference of medians | Ratio |",
            "|---|---|---|---|---|---|---|---|---|---|",
        ]
        for e in summary:
            ratio = e[f"{metric}_ratio"]
            lines.append(
                f"| {e['family']} | `{e['condition']}` | {e[f'{metric}_n']} "
                f"| {number(e[f'{metric}_median'], decimals)} "
                f"| {number(e[f'{metric}_iqr'], decimals)} "
                f"| {number(e[f'{metric}_paired_diff'], decimals, signed=True)} "
                f"| {interval(e, metric, decimals)} "
                f"| {e[f'{metric}_pairs'] or '—'} "
                f"| {number(e[f'{metric}_diff'], decimals, signed=True)} "
                f"| {'—' if ratio is None else f'{ratio:.2f}×'} |"
            )
    lines += [
        "", "## Variability of the elapsed time", "",
        f"Slow attempts took more than {SLOW} times the median of their group. Drift is the "
        "median of the second half of the run over that of the first.",
        "",
        "| Family | Group | Slow attempts | Typical slow/median | Drift "
        "| CPU (both) / elapsed | Range of TLS bytes |",
        "|---|---|---|---|---|---|---|",
    ]
    for e in summary:
        share = e["slow_share"]
        lines.append(
            f"| {e['family']} | `{e['condition']}` "
            f"| {'—' if share is None else f'{share:.0%}'} "
            f"| {number(e['slow_typical'], 2)} | {number(e['drift'], 2)} "
            f"| {number(e['cpu_over_elapsed'], 2)} | {number(e['bytes_total_range'], 0)} |"
        )
    lines += ["", "## Limits of validity", ""]
    lines += [f"- {note}" for note in limits(summary, metadata)]
    return "\n".join(lines) + "\n"


def chart(summary: list[dict]) -> str:
    """Horizontal bars of the medians with IQR lines, one panel per metric."""
    left, panel, gap, row, bar = 150, 270, 50, 20, 14
    families = [f for f in FAMILIES if any(e["family"] == f for e in summary)]
    height = 90 + len(summary) * row + len(families) * 24 + 10
    width = left + len(CHART_METRICS) * (panel + gap)
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" font-family="system-ui, sans-serif" font-size="11">',
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>',
    ]

    def text(x, y, value, anchor="start", colour="#191919", weight="normal"):
        out.append(
            f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" fill="{colour}" '
            f'font-weight="{weight}">{escape(str(value))}</text>'
        )

    for i, (name, colour) in enumerate(KINDS.items()):
        out.append(f'<rect x="{left + i * 90}" y="12" width="10" height="10" fill="{colour}"/>')
        text(left + i * 90 + 15, 21, name)
    text(left + 380, 21, "Bar: median. Line: interquartile range.", colour="#666666")

    for column, metric in enumerate(CHART_METRICS):
        title, decimals = METRICS[metric]
        x0 = left + column * (panel + gap)
        top = max((e[f"{metric}_q3"] or 0 for e in summary), default=0) or 1
        scale = (panel - 45) / top
        text(x0, 50, title, weight="bold")
        out.append(
            f'<line x1="{x0}" y1="60" x2="{x0}" y2="{height - 10}" stroke="#bbbbbb"/>'
        )
        y = 64
        for family in families:
            if column == 0:
                text(8, y + 14, family, weight="bold")
            y += 24
            for e in (e for e in summary if e["family"] == family):
                if column == 0:
                    text(left - 8, y + 11, e["condition"], "end")
                median = e[f"{metric}_median"]
                if median is None:
                    text(x0 + 4, y + 11, "no data", colour="#666666")
                else:
                    end = x0 + median * scale
                    low, high = x0 + e[f"{metric}_q1"] * scale, x0 + e[f"{metric}_q3"] * scale
                    out.append(
                        f'<rect x="{x0}" y="{y}" width="{end - x0:.1f}" height="{bar}" '
                        f'fill="{KINDS[e["kind"]]}"><title>{escape(e["condition"])}: '
                        f"{number(median, decimals)}</title></rect>"
                    )
                    out.append(
                        f'<line x1="{low:.1f}" y1="{y + bar / 2}" x2="{high:.1f}" '
                        f'y2="{y + bar / 2}" stroke="#191919" stroke-width="1.5"/>'
                    )
                    text(max(end, high) + 4, y + 11, number(median, decimals))
                y += row
    out.append("</svg>")
    return "\n".join(out) + "\n"


def repeatability(runs: list[str], summaries: list[list[dict]], metadata: list[dict]) -> str:
    """Compare the medians of two runs of the same conditions."""
    first, second = ({e["condition"]: e for e in summary} for summary in summaries)
    if first.keys() != second.keys():
        raise ValueError("the runs do not measure the same groups")

    def ranking(run: dict, metric: str) -> list[str]:
        return sorted(run, key=lambda name: (run[name][f"{metric}_median"], name))

    def change(name: str, metric: str) -> float:
        return second[name][f"{metric}_median"] / first[name][f"{metric}_median"] - 1

    lines = [f"# Repeatability of `{runs[0]}` in `{runs[1]}`", ""]
    for label, metric in (("elapsed time", "handshake_ms"), ("TLS bytes", "bytes_total")):
        same = ranking(first, metric) == ranking(second, metric)
        lines.append(f"- Ranking of the groups by median {label}: {'same' if same else 'differs'}.")
    same = all(first[n]["bytes_total_median"] == second[n]["bytes_total_median"] for n in first)
    lines.append(f"- Median TLS bytes of every group: {'equal' if same else 'not equal'}.")
    for label, metric in (("elapsed time", "handshake_ms"), ("CPU time", "cpu_total_ms")):
        changes = [change(name, metric) for name in first]
        lines.append(
            f"- Median {label} changed between {min(changes):+.1%} and {max(changes):+.1%}."
        )
    grew = sum(second[n]["handshake_ms_iqr"] > first[n]["handshake_ms_iqr"] for n in first)
    lines.append(f"- The IQR of the elapsed time grew in {grew} of {len(first)} groups.")
    loads = [meta.get("load_average_start") for meta in metadata]
    if all(loads):
        lines.append(
            f"- One-minute load average at start: {loads[0][0]:.2f} and {loads[1][0]:.2f}."
        )
    lines += [
        "",
        "| Group | Handshake ms, run 1 | run 2 | Change | Ratio to classical, run 1 | run 2 "
        "| Paired difference ms, run 1 | run 2 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for name in first:
        ratios = [run[name]["handshake_ms_ratio"] for run in (first, second)]
        differences = [run[name]["handshake_ms_paired_diff"] for run in (first, second)]
        lines.append(
            f"| `{name}` | {number(first[name]['handshake_ms_median'], 2)} "
            f"| {number(second[name]['handshake_ms_median'], 2)} "
            f"| {change(name, 'handshake_ms'):+.1%} "
            + "".join(f"| {'—' if r is None else f'{r:.2f}×'} " for r in ratios)
            + "".join(f"| {number(d, 2, signed=True)} " for d in differences)
            + "|"
        )
    return "\n".join(lines) + "\n"


def run_conditions(metadata: dict) -> dict[str, str]:
    """What should be the same in every run of a reference set. Empty if unknown."""
    environment, host = metadata.get("environment", {}), metadata.get("host", {})
    pinned = host.get("pinned_cpus") or {}
    images = host.get("image_ids") or {}
    values = {
        "Git revision": host.get("git_revision"),
        "tlsbench binary": host.get("server_tlsbench_sha256"),
        "images": ", ".join(images[name] for name in sorted(images)),
        "OpenSSL": environment.get("openssl_version"),
        "CPU": environment.get("cpu_model"),
        "protocol version": metadata.get("protocol_version"),
        "measured attempts per group": metadata.get("reps_per_condition"),
        "warm-ups per group": metadata.get("warmups_per_condition"),
        "pinned CPUs": (
            f"server {pinned.get('server') or 'no'}, client {pinned.get('client') or 'no'}"
            if "pinned_cpus" in host else None
        ),
    }
    return {name: "" if value is None else str(value) for name, value in values.items()}


def run_day(metadata: dict) -> str:
    """The UTC date on which a run started, empty if unknown."""
    return str(metadata.get("started_utc", ""))[:10]


def differing(runs: list[str], metadata: list[dict]) -> list[str]:
    """What keeps the runs from being repetitions of one measurement on different days."""
    notes = []
    if len(set(runs)) < len(runs):
        notes.append("The same run is given more than once.")
    unknown = [run for run, meta in zip(runs, metadata, strict=True) if not meta]
    if unknown:
        notes.append(f"No metadata for {', '.join(unknown)}.")
    known = [run_conditions(meta) for meta in metadata if meta]
    for name in known[0] if known else ():
        values = {run[name] for run in known}
        if len(values) > 1:
            notes.append(f"The runs differ in {name}.")
    days = [run_day(meta) for meta in metadata if run_day(meta)]
    if len(set(days)) < len(days):
        notes.append("Some runs started on the same UTC day.")
    return notes


def several_runs(runs: list[str], summaries: list[list[dict]], metadata: list[dict]) -> str:
    """Compare three or more runs of the same conditions."""
    by_group = [{e["condition"]: e for e in summary} for summary in summaries]
    names = list(by_group[0])
    if any(run.keys() != by_group[0].keys() for run in by_group):
        raise ValueError("the runs do not measure the same groups")
    labels = [f"run {i}" for i in range(1, len(runs) + 1)]

    def table(*columns: str) -> list[str]:
        return [f"| {' | '.join(columns)} |", "|---" * len(columns) + "|"]

    def row(*cells: str) -> str:
        return f"| {' | '.join(cells)} |"

    lines = [f"# Repeatability across {len(runs)} runs", ""]
    lines += table(
        "Run", "Id", "Day (UTC)", "Git revision", "Successful attempts", "Load at start"
    )
    for label, run, summary, meta in zip(labels, runs, summaries, metadata, strict=True):
        load = meta.get("load_average_start")
        revision = meta.get("host", {}).get("git_revision")
        lines.append(row(
            label.removeprefix("run "), f"`{run}`", run_day(meta) or "—",
            f"`{revision[:7]}`" if revision else "—",
            f"{sum(e['successes'] for e in summary)}/{sum(e['attempts'] for e in summary)}",
            f"{load[0]:.2f}" if load else "—",
        ))
    lines += ["", "## Conditions", ""]
    lines += [f"- {note}" for note in differing(runs, metadata)] or [
        "- The metadata shows no difference between the runs in code, images, "
        "OpenSSL, CPU, protocol or pinning, and they ran on different days."
    ]

    lines += ["", "## Agreement", ""]
    for title, metric in (("elapsed time", "handshake_ms"), ("TLS bytes", "bytes_total")):
        rankings = {
            tuple(sorted(run, key=lambda name: (run[name][f"{metric}_median"], name)))
            for run in by_group
        }
        lines.append(
            f"- Ranking of the groups by median {title}: "
            f"{'the same in every run' if len(rankings) == 1 else 'differs between runs'}."
        )
    equal = all(
        len({run[name]["bytes_total_median"] for run in by_group}) == 1 for name in names
    )
    lines.append(f"- Median TLS bytes of every group: {'equal' if equal else 'not equal'}.")
    for title, metric in (("elapsed time", "handshake_ms"), ("CPU time", "cpu_total_ms")):
        spreads = []
        for name in names:
            medians = [run[name][f"{metric}_median"] for run in by_group]
            spreads.append(max(medians) / min(medians) - 1)
        lines.append(
            f"- Largest median {title} of a group over its smallest, across runs: "
            f"between {min(spreads):+.1%} and {max(spreads):+.1%}."
        )
    hybrids = [name for name in names if by_group[0][name]["kind"] != "Classical"]
    for title, metric in (("elapsed time", "handshake_ms"), ("CPU time", "cpu_total_ms")):
        lows = [run[name][f"{metric}_paired_low"] for run in by_group for name in hybrids]
        above = sum(low is not None and low > 0 for low in lows)
        lines.append(
            f"- Paired differences of {title} with a 95 % interval above zero: "
            f"{above} of {len(lows)} (hybrids times runs)."
        )

    lines += ["", "## Median elapsed handshake time (ms)", ""]
    lines += table("Group", *labels, "Largest over smallest")
    for name in names:
        medians = [run[name]["handshake_ms_median"] for run in by_group]
        lines.append(row(
            f"`{name}`", *(number(m, 2) for m in medians), f"{max(medians) / min(medians) - 1:+.1%}"
        ))
    for title, metric, decimals in (
        ("elapsed handshake time (ms)", "handshake_ms", 2),
        ("CPU time of both endpoints (ms)", "cpu_total_ms", 2),
        ("TLS bytes", "bytes_total", 0),
    ):
        lines += [
            "", f"## Paired difference from the classical group: {title}", "",
        ]
        lines += table("Group", *labels, "Range")
        for name in hybrids:
            values = [run[name][f"{metric}_paired_diff"] for run in by_group]
            known = [value for value in values if value is not None]
            span = (
                f"{number(min(known), decimals, signed=True)} to "
                f"{number(max(known), decimals, signed=True)}" if known else "—"
            )
            lines.append(row(
                f"`{name}`", *(number(v, decimals, signed=True) for v in values), span
            ))
    return "\n".join(lines) + "\n"


def unmeasured(summary: list[dict]) -> list[str]:
    """The conditions of a run that have no valid measurement."""
    return [entry["condition"] for entry in summary if not entry["handshake_ms_n"]]


def load(data: Path) -> tuple[list[dict], dict]:
    """Return the rows of a run CSV and its metadata, empty if there is none."""
    with data.open(newline="", encoding="utf-8") as lines:
        rows = list(csv.DictReader(lines))
    meta_path = data.with_name(f"{data.stem}.meta.json")
    metadata = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
    return rows, metadata


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("run", nargs="?", type=Path, help="CSV written by bench.")
    parser.add_argument("--out", type=Path, help="Output directory.")
    parser.add_argument(
        "--compare", type=Path, nargs="+", action="extend", default=[],
        help="Other runs of the same conditions, for repeatability.md.",
    )
    args = parser.parse_args(argv)
    # Run ids start with the UTC time, so the last name is the newest run.
    runs = sorted(path for path in RESULTS.glob("*.csv"))
    data = args.run or (runs[-1] if runs else None)
    if data is None or not data.is_file():
        print(f"analyze: no run CSV found ({data or RESULTS})", file=sys.stderr)
        return 2
    for other in args.compare:
        if not other.is_file():
            print(f"analyze: no run CSV found ({other})", file=sys.stderr)
            return 2
    rows, metadata = load(data)
    if not any(row.get("warmup") == "false" for row in rows):
        print(f"analyze: {data} has no measured attempts", file=sys.stderr)
        return 2

    summary = summarise(rows)
    out = args.out or data.with_name(f"{data.stem}.analysis")
    out.mkdir(parents=True, exist_ok=True)
    with (out / "summary.csv").open("w", newline="", encoding="utf-8") as target:
        writer = csv.DictWriter(target, list(summary[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(summary)
    (out / "report.md").write_text(report(data.stem, summary, metadata), encoding="utf-8")
    (out / "chart.svg").write_text(chart(summary), encoding="utf-8")
    incomplete = {data: unmeasured(summary)}
    if args.compare:
        names, summaries, metadatas = [data.stem], [summary], [metadata]
        for other in args.compare:
            other_rows, other_metadata = load(other)
            names.append(other.stem)
            summaries.append(summarise(other_rows))
            metadatas.append(other_metadata)
            incomplete[other] = unmeasured(summaries[-1])
        # Medians are compared group by group, so every run needs all of them.
        if not any(incomplete.values()):
            compare = repeatability if len(names) == 2 else several_runs
            text = compare(names, summaries, metadatas)
            (out / "repeatability.md").write_text(text, encoding="utf-8")
        for note in differing(names, metadatas):
            print(f"analyze: {note}", file=sys.stderr)
    print(out)
    for run, missing in incomplete.items():
        if missing:
            print(
                f"analyze: no valid measurement for {', '.join(missing)} in {run.name}",
                file=sys.stderr,
            )
    return 1 if any(incomplete.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
