"""Exercise the gateway's download, checksum, and extraction without Docker."""

import os
import re
import shutil
import subprocess
import tarfile
from hashlib import sha256
from pathlib import Path

import pytest

DOCKERFILE = Path(__file__).resolve().parents[2] / "docker" / "Dockerfile.gateway"


@pytest.mark.skipif(
    os.name != "posix" or shutil.which("sha256sum") is None,
    reason="requires a POSIX shell and sha256sum",
)
@pytest.mark.parametrize("tampered", [False, True], ids=["matching", "tampered"])
def test_openssl_source_is_verified_before_extraction(tmp_path: Path, tampered: bool) -> None:
    payload = tmp_path / "VERSION.dat"
    payload.write_text("synthetic release\n")
    archive = tmp_path / "fixture.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        tar.add(payload, arcname="openssl-fixture/VERSION.dat")

    data = archive.read_bytes()
    if tampered:
        archive.write_bytes(data + b"tampered")

    # Use a local fixture in place of the upstream artifact, keeping the
    # Dockerfile's actual shell commands through extraction.
    instructions = DOCKERFILE.read_text().replace("\\\n", " ").splitlines()
    run = next(line.removeprefix("RUN ") for line in instructions if line.startswith("RUN curl "))
    command, separator, _ = run.partition("&& cd openssl")
    assert separator, "expected to stop the shell command before compilation"
    command, pins = re.subn(r"\b[a-f0-9]{64}\b", sha256(data).hexdigest(), command)
    assert pins == 1, "expected one SHA-256 literal in the download step"

    curl = tmp_path / "curl"
    curl.write_text('#!/bin/sh\ncp "$TEST_ARCHIVE" openssl.tar.gz\n')
    curl.chmod(0o755)
    env = os.environ | {
        "PATH": f"{tmp_path}{os.pathsep}{os.environ.get('PATH', os.defpath)}",
        "TEST_ARCHIVE": str(archive),
        "LC_ALL": "C",
    }
    result = subprocess.run(
        ["/bin/sh", "-c", command],
        cwd=tmp_path,
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )

    extracted = tmp_path / "openssl"
    if tampered:
        assert result.returncode != 0
        assert "openssl.tar.gz: FAILED" in result.stdout
        assert not extracted.exists()
    else:
        assert result.returncode == 0, result.stderr
        assert (extracted / "VERSION.dat").read_text() == payload.read_text()
