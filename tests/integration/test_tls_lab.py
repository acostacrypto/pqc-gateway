"""Run the TLS lab in Docker. Opt in with PQC_LAB_TEST=1: it builds the images."""

import os
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest

from pqc_gateway.check import GROUPS

CLASSICAL = ("x25519", "x448", "secp384r1", "secp521r1")
HYBRID = tuple(group for group in GROUPS if group not in CLASSICAL)
STRICT_PORT = "4434"

COMPOSE_FILE = Path(__file__).resolve().parents[2] / "docker" / "docker-compose.yml"
# A separate project so the test never removes a lab started by hand.
COMPOSE = ["docker", "compose", "-p", "pqc-gateway-test", "-f", str(COMPOSE_FILE)]

pytestmark = pytest.mark.skipif(
    os.environ.get("PQC_LAB_TEST") != "1", reason="set PQC_LAB_TEST=1 to build and run the lab"
)


def _compose(*args: str, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [*COMPOSE, *args], capture_output=True, text=True, timeout=timeout, check=False
    )


@pytest.fixture(scope="module")
def lab() -> Iterator[None]:
    try:
        up = _compose("up", "--build", "-d", "--wait", timeout=1800)
        assert up.returncode == 0, up.stderr
        yield
    finally:
        _compose("down", "--volumes")


def _check(*args: str) -> subprocess.CompletedProcess[str]:
    return _compose("exec", "-T", "client", "python3", "-m", "pqc_gateway.cli", "check", *args)


@pytest.mark.parametrize("group", GROUPS)
def test_group_is_negotiated_with_a_verified_server(lab: None, group: str) -> None:
    result = _check("--group", group)
    assert result.returncode == 0, result.stderr
    assert f"group {group}" in result.stdout


@pytest.mark.parametrize("group", HYBRID)
def test_strict_policy_accepts_hybrid_groups(lab: None, group: str) -> None:
    result = _check("--port", STRICT_PORT, "--group", group)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("group", CLASSICAL)
def test_strict_policy_rejects_a_client_without_a_common_group(lab: None, group: str) -> None:
    result = _check("--port", STRICT_PORT, "--group", group)
    assert result.returncode != 0
    # The server's alert, so that an unreachable server does not pass.
    assert "alert handshake failure" in result.stderr


def test_wrong_server_name_fails(lab: None) -> None:
    result = _check("--server-name", "other.invalid")
    assert result.returncode != 0
    assert "hostname mismatch" in result.stderr


def test_server_signed_by_an_untrusted_ca_fails(lab: None) -> None:
    other = _compose(
        "exec", "-T", "client", "sh", "-c",
        "printf '[req]\\ndistinguished_name=dn\\n[dn]\\n' >/tmp/other.cnf && "
        "openssl req -config /tmp/other.cnf -x509 -newkey ec "
        "-pkeyopt ec_paramgen_curve:P-256 -noenc -days 1 -subj '/CN=Other CA' "
        "-keyout /tmp/other.key -out /tmp/other.crt",
    )
    assert other.returncode == 0, other.stderr
    result = _check("--cafile", "/tmp/other.crt")
    assert result.returncode != 0
    assert "certificate verify failed" in result.stderr


def test_client_receives_only_the_ca_certificate(lab: None) -> None:
    listing = _compose("exec", "-T", "client", "ls", "-A", "/run/pqc-trust", "/run")
    assert listing.returncode == 0, listing.stderr
    assert "ca.crt" in listing.stdout
    assert "pqc-server" not in listing.stdout
    assert ".key" not in listing.stdout
