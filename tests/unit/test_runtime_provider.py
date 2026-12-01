"""Exercise the gateway's build-time provider check without a Docker daemon."""

import os
import subprocess
from pathlib import Path

import pytest

CHECK = Path(__file__).resolve().parents[2] / "docker" / "check-runtime-provider.sh"
DEFAULT_ONLY = "Providers:\n  default\n    name: OpenSSL Default Provider\n    status: active\n"
WITH_OQS = DEFAULT_ONLY + "  oqsprovider\n    name: OpenSSL OQS Provider\n    status: active\n"
LOOKALIKE = DEFAULT_ONLY + "  oqsprovider-other\n    name: oqsprovider\n"


@pytest.mark.parametrize(
    ("listing", "openssl_status", "expected_status"),
    [
        pytest.param(WITH_OQS, 0, 0, id="oqsprovider-loaded"),
        pytest.param(DEFAULT_ONLY, 0, 1, id="default-only"),
        pytest.param(LOOKALIKE, 0, 1, id="provider-name-must-match"),
        pytest.param(WITH_OQS, 17, 17, id="openssl-error"),
    ],
)
def test_runtime_provider_check(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    listing: str,
    openssl_status: int,
    expected_status: int,
) -> None:
    openssl = tmp_path / "openssl"
    openssl.write_text(
        "#!/bin/sh\n"
        '[ "$#" = 2 ] && [ "$1" = list ] && [ "$2" = -providers ] || exit 99\n'
        'printf "%s" "$PROVIDER_LISTING"\n'
        'exit "$OPENSSL_STATUS"\n'
    )
    openssl.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path), prepend=os.pathsep)
    monkeypatch.setenv("PROVIDER_LISTING", listing)
    monkeypatch.setenv("OPENSSL_STATUS", str(openssl_status))

    result = subprocess.run(["sh", str(CHECK)], capture_output=True, text=True, check=False)

    assert result.returncode == expected_status
    if openssl_status == 0:
        assert result.stdout == listing
    if expected_status == 1:
        assert "Expected oqsprovider to be loaded" in result.stderr
