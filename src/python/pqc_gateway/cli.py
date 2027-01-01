"""Harness command line: ``check``, ``request`` and ``bench``."""

from __future__ import annotations

import argparse

from pqc_gateway import __version__, check, profiles
from pqc_gateway import bench as benchmark


def _group_list(value: str) -> str:
    unknown = [group for group in value.split(":") if group not in check.GROUPS]
    if unknown:
        raise argparse.ArgumentTypeError(f"unknown group: {', '.join(unknown)}")
    return value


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
    offered = verify.add_mutually_exclusive_group()
    offered.add_argument("--group", choices=check.GROUPS, help="The one group to offer.")
    offered.add_argument(
        "--offer", type=_group_list, help="Groups to offer in order of preference, as A:B."
    )
    verify.add_argument(
        "--profile", help="Policy profile to connect to and check (docker/tls-profiles.conf)."
    )
    verify.add_argument("--host", default="tls-lab")
    verify.add_argument("--port", type=int, help="Default: the profile's port, or 4433.")
    verify.add_argument("--server-name", default="tls-lab")
    verify.add_argument("--cafile", default="/run/pqc-trust/ca.crt")

    request = subparsers.add_parser(
        "request",
        help="Sends one verified request through the gateway to the synthetic backend.",
    )
    sent = request.add_mutually_exclusive_group()
    sent.add_argument("--group", choices=check.GROUPS, help="The one group to offer.")
    sent.add_argument("--offer", type=_group_list, help="Groups to offer, as A:B.")
    request.add_argument(
        "--profile",
        help="The profile the gateway runs (PQC_PROFILE); its policy is checked too.",
    )
    request.add_argument("--host", default="gateway")
    request.add_argument("--port", type=int, default=8443)
    request.add_argument("--server-name", default="gateway")
    request.add_argument("--cafile", default="/run/pqc-gateway-trust/ca.crt")

    bench = subparsers.add_parser(
        "bench",
        help="Measures every group in interleaved blocks and writes CSV and metadata.",
    )
    bench.add_argument("--reps", type=int, default=1000, help="Measured attempts per group.")
    bench.add_argument("--warmups", type=int, default=5, help="Warm-up attempts per group.")
    bench.add_argument("--seed", type=int, help="Run-order seed; drawn and recorded if omitted.")
    bench.add_argument("--out", default="benchmarks/results", help="Output directory.")
    bench.add_argument("--host", default="tls-lab")
    bench.add_argument("--port", type=int, default=4435)
    bench.add_argument("--server-name", default="tls-lab")
    bench.add_argument("--cafile", default="/run/pqc-trust/ca.crt")
    bench.add_argument(
        "--host-info", default="{}", help="JSON object about the host, copied into the metadata."
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entry point. Returns the exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command in ("check", "request"):
        profile = None
        if args.profile:
            known = profiles.load()
            if args.profile not in known:
                parser.error(f"unknown profile {args.profile}; choose from {', '.join(known)}")
            profile = known[args.profile]
        offer = args.offer or args.group or (profile.groups[0] if profile else "X25519MLKEM768")
        port = args.port or (profile.port if profile else 4433)
        return check.run(
            offer,
            args.host,
            port,
            args.server_name,
            args.cafile,
            profile=profile,
            http=args.command == "request",
        )
    if args.command == "bench":
        return benchmark.run(args)
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
