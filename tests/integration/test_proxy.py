"""Run the gateway in Docker. Opt in with PQC_LAB_TEST=1: it builds the images."""

import json
import os
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from pqc_gateway import profiles

PROFILES = profiles.load()
COMPOSE_FILE = Path(__file__).resolve().parents[2] / "docker" / "docker-compose.yml"
# A separate project so the test never removes a lab started by hand.
COMPOSE = ["docker", "compose", "-p", "pqc-gateway-proxy-test", "-f", str(COMPOSE_FILE)]

pytestmark = pytest.mark.skipif(
    os.environ.get("PQC_LAB_TEST") != "1", reason="set PQC_LAB_TEST=1 to build and run the lab"
)


def _compose(*args: str, profile: str = "strict-standard", timeout: int = 120):
    return subprocess.run(
        [*COMPOSE, *args], capture_output=True, text=True, timeout=timeout, check=False,
        env=os.environ | {"PQC_PROFILE": profile},
    )


def _start(profile: str) -> None:
    up = _compose("up", "--build", "-d", "--wait", profile=profile, timeout=1800)
    assert up.returncode == 0, up.stderr


@pytest.fixture(scope="module")
def stack() -> Iterator[None]:
    try:
        _start("strict-standard")
        yield
    finally:
        _compose("down", "--volumes")


def _request(*args: str) -> subprocess.CompletedProcess[str]:
    return _compose(
        "exec", "-T", "client", "python3", "-m", "pqc_gateway.cli", "request", *args
    )


def _answer(result: subprocess.CompletedProcess[str]) -> dict:
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout.split("backend: ", 1)[1])


def test_a_verified_request_reaches_the_backend(stack: None) -> None:
    answer = _answer(_request("--profile", "strict-standard"))
    assert answer["service"] == "pqc-gateway synthetic backend"
    assert (answer["tls_group"], answer["tls_group_kind"]) == ("X25519MLKEM768", "hybrid")


def test_a_strict_profile_keeps_a_classical_client_out(stack: None) -> None:
    result = _request("--group", "x25519")
    assert result.returncode != 0
    assert "alert handshake failure" in result.stderr
    assert "backend:" not in result.stdout


def test_a_group_header_from_the_client_is_replaced(stack: None) -> None:
    sent = _compose(
        "exec", "-T", "client", "sh", "-c",
        "printf 'GET / HTTP/1.1\\r\\nHost: gateway\\r\\nX-TLS-Group: forged\\r\\n"
        "Connection: close\\r\\n\\r\\n' | openssl s_client -quiet -ign_eof "
        "-connect gateway:8443 -servername gateway -CAfile /run/pqc-gateway-trust/ca.crt "
        "-verify_return_error -groups X25519MLKEM768",
    )
    assert '"tls_group": "X25519MLKEM768"' in sent.stdout, sent.stderr
    assert "forged" not in sent.stdout


def _connect(service: str, address: str) -> str:
    """Return ``open``, or the name of the error, for a TCP connection to the backend."""
    script = (
        "import socket, sys\n"
        "try: socket.create_connection((sys.argv[1], 8080), 3); print('open')\n"
        "except OSError as error: print(type(error).__name__)"
    )
    return _compose("exec", "-T", service, "python3", "-c", script, address).stdout.strip()


def test_the_client_cannot_reach_the_backend(stack: None) -> None:
    resolved = _compose("exec", "-T", "client", "getent", "hosts", "backend")
    assert resolved.returncode == 2, resolved.stdout

    # Nor by address, which the backend itself can use.
    address = _compose("exec", "-T", "backend", "hostname", "-i").stdout.strip()
    assert _connect("backend", address) == "open"
    assert _connect("client", address) not in ("open", "")


def test_private_keys_stay_in_the_gateway(stack: None) -> None:
    private = _compose("exec", "-T", "gateway", "ls", "-A", "/run/pqc-server")
    assert "server.key" in private.stdout.split(), private.stderr
    assert "ca.key" not in private.stdout.split()

    trust = _compose("exec", "-T", "client", "ls", "-A", "/run/pqc-gateway-trust")
    assert trust.stdout.split() == ["ca.crt"], trust.stderr
    write = _compose("exec", "-T", "client", "touch", "/run/pqc-gateway-trust/ca.crt")
    assert write.returncode != 0
    assert "Read-only file system" in write.stderr


def _eventually(seconds: int = 30) -> subprocess.CompletedProcess[str]:
    """Send requests until one succeeds: the gateway asks for the address every 5 s."""
    deadline = time.monotonic() + seconds
    result = _request()
    while result.returncode != 0 and time.monotonic() < deadline:
        time.sleep(1)
        result = _request()
    return result


def _backend_address() -> str:
    return _compose("exec", "-T", "backend", "hostname", "-i").stdout.strip()


def test_the_gateway_answers_502_without_its_backend(stack: None) -> None:
    assert _compose("stop", "backend").returncode == 0
    try:
        result = _request()
    finally:
        _start("strict-standard")
    assert result.returncode != 0
    assert "no backend reply (502" in result.stderr or "(504" in result.stderr
    assert _eventually().returncode == 0


def test_the_gateway_finds_a_backend_that_came_back_elsewhere(stack: None) -> None:
    before_id = _compose("ps", "-q", "gateway").stdout.strip()
    before = _backend_address()
    assert _compose("stop", "backend").returncode == 0
    # Takes the address that the backend just left.
    holder = subprocess.run(
        ["docker", "run", "-d", "--rm", "--network", f"{COMPOSE[3]}_backend-net",
         "pqc-gateway-client:local", "sleep", "120"],
        capture_output=True, text=True, timeout=60, check=True,
    ).stdout.strip()
    try:
        _start("strict-standard")
        assert _backend_address() != before
        answer = _answer(_eventually())
    finally:
        subprocess.run(["docker", "rm", "-f", holder], capture_output=True, timeout=60)
    assert answer["tls_group"] == "X25519MLKEM768"
    assert _compose("ps", "-q", "gateway").stdout.strip() == before_id  # It was not restarted.


def test_the_compatible_profile_records_a_classical_client(stack: None) -> None:
    _start("compatible")
    classical = _answer(_request("--profile", "compatible", "--group", "x25519"))
    assert classical["tls_group_kind"] == "classical"
    other = _answer(_request("--profile", "compatible", "--group", "secp384r1"))
    assert (other["tls_group"], other["tls_group_kind"]) == ("secp384r1", "classical")
    preferred = _answer(
        _request("--profile", "compatible", "--offer", "x25519:X25519MLKEM768")
    )
    assert preferred["tls_group_kind"] == "hybrid"
    logs = _compose("logs", "backend").stdout
    assert "(classical)" in logs and "(hybrid)" in logs

    # TLS 1.2 has x25519 too, so only the protocol version can stop this client.
    # strict-standard would refuse it anyway, for lack of a common group.
    old = _compose(
        "exec", "-T", "client", "sh", "-c",
        "openssl s_client -connect gateway:8443 -servername gateway -tls1_2 -groups x25519 "
        "-CAfile /run/pqc-gateway-trust/ca.crt -verify_return_error </dev/null",
        profile="compatible",
    )
    assert old.returncode != 0
    assert "alert protocol version" in old.stderr


@pytest.mark.parametrize("profile", ["strict-all", "strict-code"])
def test_the_gateway_applies_the_experimental_profiles(stack: None, profile: str) -> None:
    _start(profile)
    for group in PROFILES[profile].groups:
        answer = _answer(_request("--profile", profile, "--group", group))
        assert (answer["tls_group"].lower(), answer["tls_group_kind"]) == (group.lower(), "hybrid")
    refused = _request("--group", "x25519")
    assert refused.returncode != 0
    assert "alert handshake failure" in refused.stderr


@pytest.mark.parametrize("service", ["tls-lab", "gateway", "backend", "client"])
def test_every_container_is_hardened(stack: None, service: str) -> None:
    container = _compose("ps", "-q", service).stdout.strip()
    found = subprocess.run(
        ["docker", "inspect", "--format", "{{json .HostConfig}}", container],
        capture_output=True, text=True, timeout=60, check=True,
    )
    settings = json.loads(found.stdout)
    assert settings["ReadonlyRootfs"] is True
    assert settings["CapDrop"] == ["ALL"]
    assert "no-new-privileges:true" in settings["SecurityOpt"]
    assert settings["PidsLimit"] == 128
    write = _compose("exec", "-T", service, "touch", "/etc/written")
    assert write.returncode != 0
    assert "Read-only file system" in write.stderr
