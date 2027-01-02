"""Check the component list and the scan exceptions (ADR-0006), offline."""

import importlib.util
import json
import re
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "compiled_components", ROOT / ".github" / "scripts" / "compiled_components.py"
)
script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(script)


def _listed() -> list[dict]:
    return script.components(
        (ROOT / "docker" / "Dockerfile.gateway").read_text(encoding="utf-8"),
        (ROOT / "pyproject.toml").read_text(encoding="utf-8"),
    )


def test_every_compiled_component_is_listed_with_its_pin() -> None:
    listed = {component["name"]: component for component in _listed()}
    assert set(listed) == {"openssl", "nginx", "liboqs", "oqs-provider", "tlsbench"}
    assert listed["openssl"]["cpe"].startswith("cpe:2.3:a:openssl:openssl:3.5.")
    assert re.search(r"@[0-9a-f]{40}$", listed["liboqs"]["purl"])
    assert "cpe" not in listed["tlsbench"]


def test_merging_adds_only_what_the_image_sbom_lacks() -> None:
    listed = _listed()
    sbom = {"components": [{"name": "openssl", "version": listed[0]["version"]}]}
    merged = script.merge(sbom, listed)["components"]
    assert [c["name"] for c in merged] == [c["name"] for c in listed]
    assert script.merge({"components": merged}, listed)["components"] == merged


def _report(*identifiers: str, related: str | None = None) -> dict:
    matches = [{"vulnerability": {"id": identifier}} for identifier in identifiers]
    if related:
        matches.append(
            {"vulnerability": {"id": "GHSA-x"}, "relatedVulnerabilities": [{"id": related}]}
        )
    return {"matches": matches}


@pytest.mark.parametrize(
    ("report", "status"),
    [
        (_report(script.CANARY_CVE), 0),
        (_report(related=script.CANARY_CVE), 0),
        (_report("CVE-2000-0001"), 1),
        (_report(), 1),
        ({}, 1),
        (None, 1),  # The scanner wrote something else, or nothing.
    ],
)
def test_the_canary_must_be_reported_by_name(
    tmp_path: Path, report: dict | None, status: int
) -> None:
    path = tmp_path / "report.json"
    path.write_text("not a report" if report is None else json.dumps(report))
    assert script.main(["--check-canary", str(path)]) == status
    assert script.main(["--check-canary", str(tmp_path / "missing")]) == 1


def test_the_canary_component_is_the_release_with_that_vulnerability(tmp_path: Path) -> None:
    out = tmp_path / "canary.cdx.json"
    assert script.main(["--canary", "--out", str(out)]) == 0
    [component] = json.loads(out.read_text())["components"]
    assert (component["name"], component["version"]) == ("openssl", script.CANARY_VERSION)
    workflow = (ROOT / ".github" / "workflows" / "security.yml").read_text(encoding="utf-8")
    assert "--check-canary canary.grype.json" in workflow


def test_the_audit_leaves_out_only_the_packaging_tools() -> None:
    workflow = (ROOT / ".github" / "workflows" / "security.yml").read_text(encoding="utf-8")
    assert re.findall(r"--exclude (\S+)", workflow) == [
        "pip", "setuptools", "wheel", "pqc-gateway-harness",
    ]


@pytest.mark.parametrize("workflow", ["ci.yml", "security.yml"])
def test_bandit_reads_all_the_python_code(workflow: str) -> None:
    text = (ROOT / ".github" / "workflows" / workflow).read_text(encoding="utf-8")
    assert "bandit -r src/python benchmarks/scripts .github/scripts -ll -ii" in text


def test_scan_exceptions_say_why_and_have_not_expired() -> None:
    trivy = (ROOT / ".trivyignore.yaml").read_text(encoding="utf-8")
    trivy = "\n".join(line for line in trivy.splitlines() if not line.startswith("#"))
    entries = len(re.findall(r"^\s*- id:", trivy, re.MULTILINE))
    assert len(re.findall(r"^\s*statement:", trivy, re.MULTILINE)) == entries
    expiries = re.findall(r"^\s*expired_at:\s*(\S+)", trivy, re.MULTILINE)
    assert len(expiries) == entries

    grype = (ROOT / ".grype.yaml").read_text(encoding="utf-8")
    ignored = len(re.findall(r"^\s*- vulnerability:", grype, re.MULTILINE))
    dates = re.findall(r"^\s*# expires: (\d{4}-\d{2}-\d{2})$", grype, re.MULTILINE)
    assert len(dates) == ignored
    assert all(date.fromisoformat(day) >= date.today() for day in dates + expiries)


WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
SCANNERS = ROOT / ".github" / "scanners" / "docker-compose.yml"


def test_actions_are_pinned_to_a_commit_with_their_version() -> None:
    uses = [
        line.strip().removeprefix("- ")
        for workflow in WORKFLOWS
        for line in workflow.read_text(encoding="utf-8").splitlines()
        # A workflow of this repository runs from the same commit.
        if re.match(r"\s*(- )?uses: (?!\./)", line)
    ]
    assert uses
    for line in uses:
        assert re.fullmatch(r"uses: [\w./-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+", line), line


def test_scanners_are_pinned_by_digest_and_used_from_one_place() -> None:
    images = re.findall(r"^\s*image: (\S+)$", SCANNERS.read_text(encoding="utf-8"), re.MULTILINE)
    assert [image.split(":")[0] for image in images] == [
        "aquasec/trivy", "anchore/syft", "anchore/grype",
    ]
    for image in images:
        assert re.fullmatch(r"[\w/]+:v?\d+\.\d+\.\d+@sha256:[0-9a-f]{64}", image), image
    for workflow in WORKFLOWS:
        text = workflow.read_text(encoding="utf-8")
        assert not re.search(r"aquasec/|anchore/|:latest\b", text), workflow.name


def test_no_scanner_gets_the_docker_socket() -> None:
    for path in (SCANNERS, *WORKFLOWS):
        assert "docker.sock" not in path.read_text(encoding="utf-8"), path.name


def _release_jobs() -> dict[str, str]:
    text = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    parts = re.split(r"^  (\w+):\n", text.split("\njobs:\n")[1], flags=re.MULTILINE)
    return dict(zip(parts[1::2], parts[2::2], strict=True))


def test_nothing_is_published_before_the_gates() -> None:
    jobs = _release_jobs()
    assert list(jobs) == ["security", "build", "publish", "sign", "release"]
    assert "uses: ./.github/workflows/security.yml" in jobs["security"]
    assert "needs: [security, build]" in jobs["publish"]
    assert "if: github.ref_type == 'tag'" in jobs["publish"]
    assert "needs: publish" in jobs["sign"]
    assert "needs: [publish, sign]" in jobs["release"]
    for gate in ("merge-base --is-ancestor", 'PQC_LAB_TEST: "1"', "--exit-code 1"):
        assert gate in jobs["build"]
    security = (ROOT / ".github" / "workflows" / "security.yml").read_text(encoding="utf-8")
    assert re.search(r"^  workflow_call:$", security, re.MULTILINE)


def test_each_release_job_writes_only_what_it_needs() -> None:
    writes = {
        name: set(re.findall(r"^      ([\w-]+): write", body, re.MULTILINE))
        for name, body in _release_jobs().items()
    }
    assert writes == {
        "security": set(),
        "build": set(),
        "publish": {"packages"},
        "sign": {"packages", "id-token"},
        "release": {"contents"},
    }


def test_the_release_signs_the_digest() -> None:
    sign = _release_jobs()["sign"].replace("\\\n", " ")
    commands = re.findall(r"cosign (?:sign|attest) --yes[^\n]*", sign)
    assert len(commands) == 2
    assert all('"$IMAGE@$DIGEST"' in command for command in commands)
