"""Run the TLS lab in Docker. Opt in with PQC_LAB_TEST=1: it builds the images."""

import os
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest

from pqc_gateway.check import GROUPS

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


def test_wrong_server_name_fails(lab: None) -> None:
    assert _check("--server-name", "other.invalid").returncode != 0


def test_client_receives_only_the_ca_certificate(lab: None) -> None:
    listing = _compose("exec", "-T", "client", "ls", "-A", "/run/pqc-trust", "/run")
    assert listing.returncode == 0, listing.stderr
    assert "ca.crt" in listing.stdout
    assert "pqc-server" not in listing.stdout
    assert ".key" not in listing.stdout
