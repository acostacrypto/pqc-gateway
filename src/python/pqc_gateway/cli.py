"""Harness command line: ``check`` one connection or ``bench`` all groups."""

from __future__ import annotations

import argparse

from pqc_gateway import __version__, check
from pqc_gateway import bench as benchmark


def build_parser() -> argparse.ArgumentParser:
    """Return the harness CLI parser."""
    parser = argparse.ArgumentParser(
        prog="pqc-gateway-harness",
        description="Orchestrates measurements of classical and hybrid TLS 1.3 handshakes.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version="%(prog)s " + __version__,
    )
    subparsers = parser.add_subparsers(dest="command")

    verify = subparsers.add_parser(
        "check",
        help="Makes one verified TLS 1.3 connection and reports the negotiated group.",
    )
    verify.add_argument("--group", choices=check.GROUPS, default="X25519MLKEM768")
    verify.add_argument("--host", default="gateway")
    verify.add_argument("--port", type=int, default=4433)
    verify.add_argument("--server-name", default="gateway")
    verify.add_argument("--cafile", default="/run/pqc-trust/ca.crt")

    bench = subparsers.add_parser(
        "bench",
        help="Measures every group in interleaved blocks and writes CSV and metadata.",
    )
    bench.add_argument("--reps", type=int, default=100, help="Measured attempts per group.")
    bench.add_argument("--warmups", type=int, default=5, help="Warm-up attempts per group.")
    bench.add_argument("--seed", type=int, help="Run-order seed; drawn and recorded if omitted.")
    bench.add_argument("--out", default="benchmarks/results", help="Output directory.")
    bench.add_argument("--host", default="gateway")
    bench.add_argument("--port", type=int, default=4435)
    bench.add_argument("--server-name", default="gateway")
    bench.add_argument("--cafile", default="/run/pqc-trust/ca.crt")
    bench.add_argument(
        "--host-info", default="{}", help="JSON object about the host, copied into the metadata."
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entry point. Returns the exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "check":
        return check.run(args.group, args.host, args.port, args.server_name, args.cafile)
    if args.command == "bench":
        return benchmark.run(args)
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
