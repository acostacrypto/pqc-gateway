"""Check the gateway's OQS source pins without Docker or network access."""

import re
import subprocess
from pathlib import Path

import pytest

DOCKER = Path(__file__).resolve().parents[2] / "docker"


@pytest.mark.parametrize("name", ["LIBOQS_REF", "OQS_PROVIDER_REF"])
def test_dockerfile_defaults_to_full_commits(name: str) -> None:
    dockerfile = (DOCKER / "Dockerfile.gateway").read_text(encoding="utf-8")
    assert re.search(rf"^ARG {name}=[0-9a-f]{{40}}$", dockerfile, re.MULTILINE)


def test_nginx_has_a_version_and_a_sha256() -> None:
    dockerfile = (DOCKER / "Dockerfile.gateway").read_text(encoding="utf-8")
    assert re.search(r"^ARG NGINX_VERSION=\d+\.\d+\.\d+$", dockerfile, re.MULTILINE)
    assert re.search(r"^ARG NGINX_SHA256=[0-9a-f]{64}$", dockerfile, re.MULTILINE)


def _git(repo: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


@pytest.fixture
def source_repo(tmp_path: Path) -> tuple[Path, str]:
    source = tmp_path / "upstream"
    source.mkdir()
    _git(source, "init", "--quiet", "--object-format=sha1", "--initial-branch=main")
    _git(source, "config", "user.name", "Test")
    _git(source, "config", "user.email", "test@example.invalid")
    _git(source, "config", "commit.gpgsign", "false")
    _git(source, "commit", "--quiet", "--allow-empty", "-m", "Release")
    pinned = _git(source, "rev-parse", "HEAD")
    _git(source, "tag", "v1.0")
    _git(source, "commit", "--quiet", "--allow-empty", "-m", "Advance main")
    return source, pinned


def _fetch(source: Path, ref: str, destination: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["sh", str(DOCKER / "fetch-oqs-source.sh"), source.as_uri(), ref, str(destination)],
        capture_output=True,
        text=True,
        check=False,
    )


def test_checkout_stays_at_pin_when_main_advances(
    tmp_path: Path, source_repo: tuple[Path, str]
) -> None:
    source, pinned = source_repo
    destination = tmp_path / "checkout"
    result = _fetch(source, pinned, destination)
    assert result.returncode == 0, result.stderr
    assert _git(destination, "rev-parse", "HEAD") == pinned
    assert _git(destination, "rev-parse", "--is-shallow-repository") == "true"


@pytest.mark.parametrize("ref", ["main", "v1.0", "123abcd", ""])
def test_non_commit_refs_are_rejected(
    tmp_path: Path, source_repo: tuple[Path, str], ref: str
) -> None:
    source, _ = source_repo
    destination = tmp_path / "checkout"
    result = _fetch(source, ref, destination)
    assert result.returncode != 0
    assert "Expected a full lowercase Git commit SHA" in result.stderr
    assert not destination.exists()


def test_full_sha_named_tag_cannot_replace_a_missing_commit(
    tmp_path: Path, source_repo: tuple[Path, str]
) -> None:
    source, _ = source_repo
    destination = tmp_path / "checkout"
    missing = "1" * 40
    _git(source, "tag", missing)
    assert _fetch(source, missing, destination).returncode != 0
    with pytest.raises(subprocess.CalledProcessError):
        _git(destination, "rev-parse", "--verify", "HEAD")
