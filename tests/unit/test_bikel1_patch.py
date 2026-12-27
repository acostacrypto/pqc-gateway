"""Check the oqs-provider patch against synthetic source, without a build."""

import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "docker" / "enable-x25519-bikel1.sh"
DISABLED = "    {65042, 128, -1, 0, -1, 0, 1},\n"
OTHER = "    {65040, 128, -1, 0, -1, 0, 1},\n"

pytestmark = pytest.mark.skipif(os.name != "posix", reason="requires a POSIX shell")


def _patch(path: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["sh", str(SCRIPT), str(path)], capture_output=True, text=True, check=False
    )


def test_only_the_x25519_bikel1_entry_is_enabled(tmp_path: Path) -> None:
    source = tmp_path / "capabilities.c"
    source.write_text(OTHER + DISABLED)
    result = _patch(source)
    assert result.returncode == 0, result.stderr
    assert source.read_text() == (
        OTHER + "    {65042, 128, TLS1_3_VERSION, 0, DTLS1_3_VERSION, 0, 1},\n"
    )


@pytest.mark.parametrize("content", [OTHER, DISABLED + DISABLED], ids=["absent", "repeated"])
def test_unexpected_source_fails_unchanged(tmp_path: Path, content: str) -> None:
    source = tmp_path / "capabilities.c"
    source.write_text(content)
    assert _patch(source).returncode != 0
    assert source.read_text() == content
