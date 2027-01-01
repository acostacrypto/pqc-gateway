"""Run the TLS lab in Docker. Opt in with PQC_LAB_TEST=1: it builds the images."""

import csv
import io
import json
import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from pqc_gateway import profiles
from pqc_gateway.check import GROUPS

CLASSICAL = ("x25519", "x448", "secp384r1", "secp521r1")
HYBRID = tuple(group for group in GROUPS if group not in CLASSICAL)
STRICT_PORT = "4434"
PROFILES = profiles.load()

COMPOSE_FILE = Path(__file__).resolve().parents[2] / "docker" / "docker-compose.yml"
TAP_RELAY = Path(__file__).with_name("tap_relay.py")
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


@pytest.mark.parametrize(
    ("profile", "group"),
    [(name, group) for name in ("strict-standard", "strict-code", "compatible")
     for group in PROFILES[name].groups],
)
def test_profile_accepts_each_of_its_groups(lab: None, profile: str, group: str) -> None:
    result = _check("--profile", profile, "--group", group)
    assert result.returncode == 0, result.stderr
    assert f"group {group} ({profiles.kind(group)}), allowed by profile" in result.stdout


@pytest.mark.parametrize(
    ("profile", "group"),
    [
        ("strict-all", "x25519"),
        ("strict-standard", "x25519"),
        ("strict-standard", "x448_mlkem768"),
        ("strict-code", "x25519"),
        ("strict-code", "X25519MLKEM768"),
        ("compatible", "x448"),
    ],
)
def test_profile_rejects_other_groups(lab: None, profile: str, group: str) -> None:
    result = _check("--profile", profile, "--group", group)
    assert result.returncode != 0
    assert "alert handshake failure" in result.stderr


def test_compatible_profile_picks_hybrid_over_the_client_order(lab: None) -> None:
    result = _check("--profile", "compatible", "--offer", "x25519:X25519MLKEM768")
    assert result.returncode == 0, result.stderr
    assert "group X25519MLKEM768 (hybrid)" in result.stdout

    # It gets there with a HelloRetryRequest: the client sent no hybrid share.
    measured = _compose(
        "exec", "-T", "client", "tlsbench", "client", "--host", "tls-lab",
        "--port", str(PROFILES["compatible"].port), "--server-name", "tls-lab",
        "--cafile", "/run/pqc-trust/ca.crt", "--group", "x25519:X25519MLKEM768",
    )
    report = json.loads(measured.stdout)
    assert report["group_negotiated"] == "X25519MLKEM768"
    assert report["hello_retry_request"] is True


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


def _tlsbench(group: str, server_name: str = "tls-lab") -> subprocess.CompletedProcess[str]:
    return _compose(
        "exec", "-T", "client", "tlsbench", "client", "--host", "tls-lab", "--port", "4435",
        "--server-name", server_name, "--cafile", "/run/pqc-trust/ca.crt", "--group", group,
    )


def _relayed(group: str, delay: float = 0) -> dict:
    result = subprocess.run(
        [*COMPOSE, "exec", "-T", "client", "python3", "-", group, str(delay)],
        input=TAP_RELAY.read_text(encoding="utf-8"),
        capture_output=True, text=True, timeout=120, check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@pytest.mark.parametrize("group", GROUPS)
def test_measured_bytes_match_the_wire(lab: None, group: str) -> None:
    run = _relayed(group)
    measured = run["client"]
    assert measured["success"], measured["failure_reason"]
    assert measured["group_negotiated"].lower() == group.lower()
    assert measured["measurement_issue"] is None
    assert measured["hello_retry_request"] is False
    assert measured["bytes_client_to_server"] == run["wire"]["client_to_server"]
    assert measured["bytes_server_to_client"] == run["wire"]["server_to_client"]
    assert measured["handshake_ms"] > 0
    assert measured["client_cpu_ms"] > 0
    assert measured["server_cpu_ms"] > 0


def test_waiting_counts_as_elapsed_time_but_not_as_cpu_time(lab: None) -> None:
    measured = _relayed("x25519", delay=0.3)["client"]
    assert measured["handshake_ms"] >= 300
    assert measured["client_cpu_ms"] < 100
    assert measured["server_cpu_ms"] < 100


def test_measurement_records_a_failed_verification(lab: None) -> None:
    result = _tlsbench("x25519", server_name="other.invalid")
    assert result.returncode == 1
    measured = json.loads(result.stdout)
    assert measured["success"] is False
    assert measured["failure_reason"] == "hostname mismatch"
    assert measured["handshake_ms"] is None


def test_bench_measures_every_group_with_one_client_process(lab: None) -> None:
    run = _compose(
        "exec", "-T", "client", "python3", "-m", "pqc_gateway.cli", "bench",
        "--reps", "3", "--warmups", "1", "--seed", "1", "--out", "/tmp/bench-test",
    )
    assert run.returncode == 0, run.stderr
    assert f"{3 * len(GROUPS)} measured attempts, 0 failed, 0 with" in run.stdout
    meta = _compose("exec", "-T", "client", "sh", "-c", "cat /tmp/bench-test/*.meta.json")
    metadata = json.loads(meta.stdout)
    assert metadata["completed"] is True
    assert metadata["providers"]["X25519MLKEM768"] == "default"
    assert metadata["providers"]["x448_mlkem768"] == "oqsprovider"
    assert len(metadata["environment"]["liboqs_ref"]) == 40
    assert metadata["environment"]["tlsbench_sha256"]

    data = _compose("exec", "-T", "client", "sh", "-c", "cat /tmp/bench-test/*.csv")
    rows = list(csv.DictReader(io.StringIO(data.stdout)))
    assert len(rows) == 4 * len(GROUPS)
    for row in rows:
        group = row["condition"]
        assert row["group_offered"] == row["group_expected"] == group
        assert row["group_negotiated"].lower() == group.lower()
        assert row["provider"] == metadata["providers"][group]
        sent, received = (
            int(row[f"bytes_{way}"]) for way in ("client_to_server", "server_to_client")
        )
        # The server sends its certificate, so it always sends more.
        assert int(row["bytes_total"]) == sent + received and sent < received
        client, server, both = (
            float(row[f"{name}_ms"]) for name in ("client_cpu", "server_cpu", "cpu_total")
        )
        assert client > 0 and server > 0 and both == pytest.approx(client + server, abs=1e-5)


def test_client_receives_only_the_ca_certificate(lab: None) -> None:
    listing = _compose("exec", "-T", "client", "ls", "-A", "/run/pqc-trust", "/run")
    assert listing.returncode == 0, listing.stderr
    assert "ca.crt" in listing.stdout
    assert "pqc-server" not in listing.stdout
    assert ".key" not in listing.stdout
    write = _compose("exec", "-T", "client", "touch", "/run/pqc-trust/ca.crt")
    assert write.returncode != 0
    assert "Read-only file system" in write.stderr


def test_the_ca_key_does_not_outlive_the_signing(lab: None) -> None:
    listing = _compose("exec", "-T", "tls-lab", "ls", "-A", "/run/pqc-server")
    assert "server.key" in listing.stdout.split(), listing.stderr
    assert "ca.key" not in listing.stdout.split()


def test_run_benchmark_measures_the_images_it_built(lab: None, tmp_path: Path) -> None:
    script = COMPOSE_FILE.parents[1] / "benchmarks" / "scripts" / "run_benchmark.py"
    run = subprocess.run(
        # Also accepts a checkout with changes, to be usable during development.
        [sys.executable, str(script), "--allow-uncommitted", "--reps", "1", "--warmups", "0",
         "--server-cpus", "0", "--client-cpus", "1", "--out", str(tmp_path)],
        capture_output=True, text=True, timeout=1800, check=False,
        env=os.environ | {"COMPOSE_PROJECT_NAME": COMPOSE[3]},
    )
    assert run.returncode == 0, run.stderr
    [data], [meta] = tmp_path.glob("*.csv"), tmp_path.glob("*.meta.json")
    assert len(data.read_text(encoding="utf-8").splitlines()) == 1 + len(GROUPS)
    metadata = json.loads(meta.read_text(encoding="utf-8"))
    host = metadata["host"]
    assert host["image_revision"].startswith(host["git_revision"])
    assert all(image.startswith("sha256:") for image in host["image_ids"].values())
    assert host["server_tlsbench_sha256"] == metadata["environment"]["tlsbench_sha256"]
    assert host["pinned_cpus"] == {"server": "0", "client": "1"}
    assert host["stopped_services"] == ["gateway", "backend"]

    # The lab is left as it was: nothing pinned, frequent checks, all services up.
    for service in ("tls-lab", "client"):
        container = _compose("ps", "-q", service).stdout.strip()
        found = subprocess.run(
            ["docker", "inspect", "--format", "[{{.HostConfig.CpusetCpus}}] "
             "{{if .Config.Healthcheck}}{{.Config.Healthcheck.Interval}}{{end}}", container],
            capture_output=True, text=True, check=True,
        ).stdout.split()
        assert found == (["[]", "5s"] if service == "tls-lab" else ["[]"])
    up = _compose("ps", "--status", "running", "--services").stdout.split()
    assert {"tls-lab", "client", "gateway", "backend"} <= set(up)
