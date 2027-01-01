"""Check the component list and the scan exceptions (ADR-0006), offline."""

import importlib.util
import re
from datetime import date
from pathlib import Path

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
        if re.match(r"\s*(- )?uses:", line)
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


def test_a_tag_does_not_start_the_disabled_release() -> None:
    release = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    triggers = re.search(r"^on:\n((?:[ \t]+.*\n)+)", release, re.MULTILINE)
    assert triggers and triggers.group(1).split() == ["workflow_dispatch:"]
    assert re.search(r"^    if: false\b", release, re.MULTILINE)
