"""Check the host side of a benchmark run with stand-ins for docker and git."""

import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "benchmarks" / "scripts" / "run_benchmark.py"
spec = importlib.util.spec_from_file_location("run_benchmark", SCRIPT)
run_benchmark = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run_benchmark)

REVISION = "a" * 40

GIT = """
print({"rev-parse": os.environ["GIT_REVISION"], "status": os.environ["GIT_CHANGES"]}[sys.argv[1]])
"""

# The running containers report RUNNING as their revision, or what `up --build`
# built, and the CPU set it was given, or CPUSET.
DOCKER = """
log = pathlib.Path(os.environ["DOCKER_LOG"])
args = sys.argv[1:]
if args[:2] == ["compose", "-f"]:
    args = args[3:]
env = {name: value for name, value in os.environ.items() if name.startswith("PQC_")}
with log.open("a") as out:
    print(json.dumps([args, env]), file=out)
if args[0] == "up":
    if "--build" in args:
        log.with_name("built").write_text(json.dumps(env))
        sys.exit(int(os.environ.get("UP_STATUS", "0")))
elif args[:2] == ["ps", "--status"]:
    print(os.environ.get("SERVICES", ""))
elif args == ["ps", "-q"]:
    print("one\\ntwo\\nsomething-else")
elif args[0] == "ps":
    print(f"container-{args[-1]}")
elif args[0] == "inspect":
    built = json.loads(log.with_name("built").read_text())
    service = args[-1].removeprefix("container-")
    pinned = {"tls-lab": "PQC_SERVER_CPUS", "client": "PQC_CLIENT_CPUS"}[service]
    revision = os.environ.get("RUNNING") or built["PQC_REVISION"]
    cpus = os.environ.get("CPUSET", built.get(pinned, ""))
    print(f"sha256:{args[-1]}|{revision}|{cpus}")
elif "sha256sum" in args:
    print("f00d  /opt/ossl/bin/tlsbench")
elif "bench" in args:
    sys.exit(int(os.environ.get("BENCH_STATUS", "0")))
elif args[0] == "cp":
    if os.environ.get("CP_STATUS"):
        sys.exit(1)
    (pathlib.Path(args[-1]) / "run.csv").write_text("data")
"""


@pytest.fixture
def host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    tools = tmp_path / "bin"
    tools.mkdir()
    for name, body in (("git", GIT), ("docker", DOCKER)):
        tool = tools / name
        tool.write_text(f"#!{sys.executable}\nimport json, os, pathlib, sys\n{body}")
        tool.chmod(0o755)
    monkeypatch.setenv("PATH", str(tools), prepend=os.pathsep)
    monkeypatch.setenv("DOCKER_LOG", str(tmp_path / "log"))
    monkeypatch.setenv("GIT_REVISION", REVISION)
    monkeypatch.setenv("GIT_CHANGES", "")
    # Nothing about the machine that runs the tests reaches the results.
    monkeypatch.setattr(run_benchmark, "SYS", tmp_path / "sys")
    return tmp_path


def _calls(host: Path) -> list[tuple[list[str], dict[str, str]]]:
    log = host / "log"
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def _run(host: Path, *arguments: str) -> tuple[int, dict | None]:
    """Return the exit code and the host information given to ``bench``, if it ran."""
    status = run_benchmark.main([*arguments, "--out", str(host / "results")])
    bench = [args for args, _ in _calls(host) if "bench" in args]
    return status, json.loads(bench[0][bench[0].index("--host-info") + 1]) if bench else None


def _ups(host: Path) -> list[tuple[list[str], dict[str, str]]]:
    return [call for call in _calls(host) if call[0][0] == "up"]


def test_the_lab_is_built_from_the_commit_that_is_recorded(host: Path) -> None:
    status, info = _run(host, "--reps", "5")
    assert status == 0
    up, env = _ups(host)[0]
    assert {"--build", "--wait", "tls-lab", "client"} <= set(up)
    assert env["PQC_REVISION"] == REVISION
    assert (info["git_revision"], info["image_revision"]) == (REVISION, REVISION)
    assert info["git_uncommitted_changes"] is False
    assert info["image_ids"] == {
        "pqc-gateway:base": "sha256:container-tls-lab",
        "pqc-gateway-client:local": "sha256:container-client",
    }
    assert info["server_tlsbench_sha256"] == "f00d"
    [bench] = [args for args, _ in _calls(host) if "bench" in args]
    assert bench[bench.index("bench") + 1 :][:2] == ["--reps", "5"]
    assert (host / "results" / "run.csv").read_text() == "data"


def test_uncommitted_changes_stop_the_run(
    host: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("GIT_CHANGES", " M src/cpp/tlsbench.c")
    assert _run(host) == (2, None)
    assert _calls(host) == []
    assert "uncommitted" in capsys.readouterr().err


def test_a_trial_run_is_marked_as_uncommitted(host: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_CHANGES", " M src/cpp/tlsbench.c")
    status, info = _run(host, "--allow-uncommitted")
    assert status == 0
    assert info["git_uncommitted_changes"] is True
    assert info["image_revision"] == f"{REVISION}-uncommitted"


def test_containers_of_another_revision_stop_the_run(
    host: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RUNNING", "b" * 40)
    assert _run(host) == (2, None)


def test_a_lab_that_does_not_start_stops_the_run(
    host: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("UP_STATUS", "1")
    assert _run(host) == (2, None)


def test_a_failed_bench_fails_the_run_but_its_data_is_copied(
    host: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BENCH_STATUS", "1")
    assert _run(host)[0] == 1
    assert (host / "results" / "run.csv").is_file()


def test_the_run_is_quiet_and_the_lab_is_restored_after_it(
    host: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SERVICES", "backend\nclient\ntls-lab\ngateway")
    # A value left in the shell must not stay on the restored containers.
    monkeypatch.setenv("PQC_SERVER_CPUS", "7")
    status, info = _run(host, "--note", "power plan: high performance")
    assert status == 0
    assert info["stopped_services"] == ["gateway", "backend"]
    assert info["healthcheck_interval"] == "1h"
    assert info["other_running_containers"] == 1
    assert info["note"] == "power plan: high performance"
    assert info["pinned_cpus"] == {"server": None, "client": None}

    measured, restored = _ups(host)
    assert measured[1]["PQC_HEALTH_INTERVAL"] == "1h"
    assert "PQC_SERVER_CPUS" not in measured[1]
    assert "--no-build" in restored[0]
    assert "PQC_HEALTH_INTERVAL" not in restored[1]
    assert "PQC_SERVER_CPUS" not in restored[1]
    order = [
        args[0] for args, _ in _calls(host)
        if args[0] in ("stop", "up", "cp", "start")
    ]
    assert order == ["stop", "up", "cp", "up", "start"]


def test_server_and_client_are_pinned_as_asked(host: Path) -> None:
    status, info = _run(host, "--server-cpus", "0", "--client-cpus", "2-3")
    assert status == 0
    measured, restored = _ups(host)
    assert (measured[1]["PQC_SERVER_CPUS"], measured[1]["PQC_CLIENT_CPUS"]) == ("0", "2-3")
    assert "PQC_CLIENT_CPUS" not in restored[1]
    assert info["pinned_cpus"] == {"server": "0", "client": "2-3"}
    assert list(info["power"]["cpus"]) == ["0", "2", "3"]


def test_containers_that_are_not_pinned_as_asked_stop_the_run(
    host: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CPUSET", "")
    monkeypatch.setenv("SERVICES", "gateway")
    assert _run(host, "--server-cpus", "0") == (2, None)
    # The lab is put back even so.
    assert [args[0] for args, _ in _calls(host)][-2:] == ["up", "start"]


def test_results_that_cannot_be_copied_stay_in_their_volume(
    host: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("CP_STATUS", "1")
    monkeypatch.setenv("SERVICES", "gateway")
    assert _run(host)[0] == 1
    # The volume keeps them, so the lab is restored as usual.
    assert [args[0] for args, _ in _calls(host)][-2:] == ["up", "start"]
    error = capsys.readouterr().err
    assert "still in client:/app/benchmarks/results/" in error
    assert "down --volumes" in error


@pytest.mark.parametrize("cpus", ["", "a", "1,", "-2", "1 2"])
def test_a_wrong_cpu_list_is_rejected(host: Path, cpus: str) -> None:
    with pytest.raises(SystemExit):
        _run(host, f"--server-cpus={cpus}")
    assert _calls(host) == []


def test_power_settings_are_read_where_the_host_has_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run_benchmark, "SYS", tmp_path)
    empty = run_benchmark.power_settings([])
    assert (empty["on_ac_power"], empty["cpus"]["0"]["governor"]) == (None, None)

    files = {
        "class/power_supply/AC/type": "Mains",
        "class/power_supply/AC/online": "0",
        "class/power_supply/BAT0/type": "Battery",
        "firmware/acpi/platform_profile": "balanced",
        "devices/system/cpu/intel_pstate/no_turbo": "1",
        "devices/system/cpu/cpu2/cpufreq/scaling_governor": "performance",
        "devices/system/cpu/cpu2/cpufreq/cpuinfo_max_freq": "5000000",
        "devices/system/cpu/cpu2/topology/thread_siblings_list": "2-3",
    }
    for name, content in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content + "\n")
    found = run_benchmark.power_settings([2])
    assert (found["on_ac_power"], found["platform_profile"]) == (False, "balanced")
    assert found["intel_no_turbo"] == "1"
    assert found["cpus"]["2"] == {
        "governor": "performance", "energy_preference": None,
        "max_khz": "5000000", "thread_siblings": "2-3",
    }


def test_host_information_cannot_be_replaced(host: Path) -> None:
    assert _run(host, "--host-info={}") == (2, None)
