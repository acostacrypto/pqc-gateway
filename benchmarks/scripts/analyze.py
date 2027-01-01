#!/usr/bin/env python3
"""Summarise one benchmark run as docs/methodology.md defines it.

    python benchmarks/scripts/analyze.py [RUN.csv] [--out DIR]

Without RUN.csv, takes the newest run in benchmarks/results/. Writes
``summary.csv``, ``report.md`` and ``chart.svg`` to ``<RUN>.analysis/``.
Needs only the standard library; the same input gives the same output.
"""

import argparse
import csv
import json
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
    for name in sorted(conditions, key=order):
        attempts = conditions[name]
        succeeded = [row for row in attempts if row["success"] == "true"]
        valid = [row for row in succeeded if not row["measurement_issue"]]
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
    return summary


def number(value: float | None, decimals: int, signed: bool = False) -> str:
    if value is None:
        return "—"
    return f"{value:{'+' if signed else ''}.{decimals}f}"


def limits(summary: list[dict], metadata: dict) -> list[str]:
    """What restricts the reading of this run, from its metadata and data."""
    host = metadata.get("host", {})
    notes = []
    if not metadata:
        notes.append("No metadata file: the stack and machine of this run are unknown.")
    else:
        if not metadata.get("completed"):
            notes.append("**The run did not complete.**")
        if metadata.get("reps_per_condition", 0) < 100 or metadata.get(
            "warmups_per_condition", 0
        ) < 5:
            notes.append("**Pilot:** fewer than 100 measured or 5 warm-up attempts per group.")
        if not host.get("git_revision"):
            notes.append("No Git revision recorded: the code behind this run is unknown.")
        elif host.get("git_uncommitted_changes"):
            notes.append("**The checkout had uncommitted changes.**")
        if host.get("git_revision") and not host.get("image_revision"):
            notes.append(
                "The Git revision is that of the checkout. This run did not check that the "
                "images were built from it."
            )
        load = metadata.get("load_average_start")
        if load:
            notes.append(
                f"One-minute load average at start: {load[0]:.2f} on "
                f"{metadata.get('environment', {}).get('cpu_count')} CPUs."
            )
    if any(e["successes"] < e["attempts"] for e in summary):
        notes.append("Some attempts failed; metrics describe only the successful ones.")
    notes += [
        "Differences between groups include differences between implementations (OpenSSL "
        "native code, liboqs portable code and liboqs code using CPU extensions).",
        "Families pair components of different nominal strength; compare the NIST category.",
        "`x25519_bikel1` runs on a patched `oqs-provider` (ADR-0003).",
        "Authentication is classical (ECDSA P-256) in every condition.",
        "One machine, containers on a local bridge network: no real network latency or loss.",
    ]
    return notes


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
    ):
        lines.append(f"- {label}: {value if value is not None else 'not recorded'}")
    lines += ["", "![Medians by group](chart.svg)", "", "## Connection outcomes", ""]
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
            "| Family | Group | n | Median | IQR | Difference from classical | Ratio |",
            "|---|---|---|---|---|---|---|",
        ]
        for e in summary:
            ratio = e[f"{metric}_ratio"]
            lines.append(
                f"| {e['family']} | `{e['condition']}` | {e[f'{metric}_n']} "
                f"| {number(e[f'{metric}_median'], decimals)} "
                f"| {number(e[f'{metric}_iqr'], decimals)} "
                f"| {number(e[f'{metric}_diff'], decimals, signed=True)} "
                f"| {'—' if ratio is None else f'{ratio:.2f}×'} |"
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("run", nargs="?", type=Path, help="CSV written by bench.")
    parser.add_argument("--out", type=Path, help="Output directory.")
    args = parser.parse_args(argv)
    # Run ids start with the UTC time, so the last name is the newest run.
    runs = sorted(path for path in RESULTS.glob("*.csv"))
    data = args.run or (runs[-1] if runs else None)
    if data is None or not data.is_file():
        print(f"analyze: no run CSV found ({data or RESULTS})", file=sys.stderr)
        return 2
    with data.open(newline="", encoding="utf-8") as lines:
        rows = list(csv.DictReader(lines))
    if not any(row.get("warmup") == "false" for row in rows):
        print(f"analyze: {data} has no measured attempts", file=sys.stderr)
        return 2
    meta_path = data.with_name(f"{data.stem}.meta.json")
    metadata = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}

    summary = summarise(rows)
    out = args.out or data.with_name(f"{data.stem}.analysis")
    out.mkdir(parents=True, exist_ok=True)
    with (out / "summary.csv").open("w", newline="", encoding="utf-8") as target:
        writer = csv.DictWriter(target, list(summary[0]))
        writer.writeheader()
        writer.writerows(summary)
    (out / "report.md").write_text(report(data.stem, summary, metadata), encoding="utf-8")
    (out / "chart.svg").write_text(chart(summary), encoding="utf-8")
    print(out)
    if missing := [e["condition"] for e in summary if not e["handshake_ms_n"]]:
        print(f"analyze: no valid measurement for {', '.join(missing)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
