#!/usr/bin/env python3
"""List the components the gateway image compiles from source, as CycloneDX.

Image scanners read the package database, so these are declared from the pins
in docker/Dockerfile.gateway (ADR-0006).

    compiled_components.py --out compiled.cdx.json
    compiled_components.py --merge image-sbom.cdx.json --out image-sbom.cdx.json
    compiled_components.py --canary --out canary.cdx.json
    compiled_components.py --check-canary grype-canary.json
"""

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOCKERFILE = ROOT / "docker" / "Dockerfile.gateway"
# A release with a published High vulnerability that the scanner has to report.
CANARY_VERSION = "3.0.0"
CANARY_CVE = "CVE-2022-3602"


def _find(pattern: str, text: str) -> str:
    match = re.search(pattern, text, re.MULTILINE)
    if match is None:
        raise ValueError(f"not found in the Dockerfile or pyproject: {pattern}")
    return match.group(1)


def _component(name: str, version: str, purl: str, vendor: str | None) -> dict:
    component = {
        "type": "library" if name.startswith(("lib", "oqs")) else "application",
        "bom-ref": purl,
        "name": name,
        "version": version,
        "purl": purl,
        "properties": [{"name": "pqc-gateway:source", "value": "built from source"}],
    }
    if vendor:
        component["cpe"] = f"cpe:2.3:a:{vendor}:{name}:{version}:*:*:*:*:*:*:*"
    return component


def components(dockerfile: str, project: str) -> list[dict]:
    openssl = _find(r"openssl-(\d+\.\d+\.\d+)\.tar\.gz", dockerfile)
    nginx = _find(r"^ARG NGINX_VERSION=(\S+)$", dockerfile)
    liboqs = _find(r"^ARG LIBOQS_VERSION=(\S+)$", dockerfile)
    provider = _find(r"^ARG OQS_PROVIDER_VERSION=(\S+)$", dockerfile)
    liboqs_ref = _find(r"^ARG LIBOQS_REF=([0-9a-f]{40})$", dockerfile)
    provider_ref = _find(r"^ARG OQS_PROVIDER_REF=([0-9a-f]{40})$", dockerfile)
    tlsbench = _find(r'^version = "([^"]+)"$', project)
    oqs = "pkg:github/open-quantum-safe"
    return [
        _component("openssl", openssl, f"pkg:generic/openssl@{openssl}", "openssl"),
        _component("nginx", nginx, f"pkg:generic/nginx@{nginx}", "f5"),
        _component("liboqs", liboqs, f"{oqs}/liboqs@{liboqs_ref}", "openquantumsafe"),
        _component(
            "oqs-provider", provider, f"{oqs}/oqs-provider@{provider_ref}", "openquantumsafe"
        ),
        _component("tlsbench", tlsbench, f"pkg:generic/tlsbench@{tlsbench}", None),
    ]


def merge(sbom: dict, extra: list[dict]) -> dict:
    """Add to ``sbom`` the components it does not already list."""
    present = {(c.get("name"), c.get("version")) for c in sbom.get("components", [])}
    missing = [c for c in extra if (c["name"], c["version"]) not in present]
    return sbom | {"components": [*sbom.get("components", []), *missing]}


def matched(report: dict, cve: str) -> bool:
    """Whether a Grype JSON report names ``cve``, directly or as a related identifier."""
    return any(
        cve == vulnerability.get("id")
        for match in report.get("matches", [])
        for vulnerability in (match.get("vulnerability", {}), *match.get("relatedVulnerabilities",
                                                                          []))
    )


def document(listed: list[dict]) -> dict:
    return {"bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1, "components": listed}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", type=Path)
    parser.add_argument("--merge", type=Path, help="Image SBOM to complete.")
    parser.add_argument(
        "--canary",
        action="store_true",
        help="A release with known vulnerabilities, to prove that the scanner matches.",
    )
    parser.add_argument(
        "--check-canary", type=Path, help="Grype JSON report of the canary. Exit 1 if not matched."
    )
    args = parser.parse_args(argv)
    if args.check_canary:
        try:
            report = json.loads(args.check_canary.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            print(f"canary: no readable report: {error}", file=sys.stderr)
            return 1
        if not matched(report, CANARY_CVE):
            print(f"canary: the scanner did not report {CANARY_CVE}", file=sys.stderr)
            return 1
        return 0
    if args.out is None:
        parser.error("--out is required")
    if args.canary:
        result = document(
            [_component(
                "openssl", CANARY_VERSION, f"pkg:generic/openssl@{CANARY_VERSION}", "openssl"
            )]
        )
    else:
        listed = components(
            DOCKERFILE.read_text(encoding="utf-8"),
            (ROOT / "pyproject.toml").read_text(encoding="utf-8"),
        )
        if args.merge:
            result = merge(json.loads(args.merge.read_text(encoding="utf-8")), listed)
        else:
            result = document(listed)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
