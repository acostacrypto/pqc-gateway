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

# The running containers report RUNNING as their revision, or what `up` built.
DOCKER = """
log = pathlib.Path(os.environ["DOCKER_LOG"])
args = sys.argv[1:]
if args[:2] == ["compose", "-f"]:
    args = args[3:]
with log.open("a") as out:
    print(json.dumps([args, os.environ.get("PQC_REVISION")]), file=out)
if args[0] == "up":
    log.with_name("built").write_text(os.environ["PQC_REVISION"])
    sys.exit(int(os.environ.get("UP_STATUS", "0")))
elif args[0] == "ps":
    print(f"container-{args[-1]}")
elif args[0] == "inspect":
    built = log.with_name("built").read_text()
    print(f"sha256:{args[-1]}", os.environ.get("RUNNING") or built)
elif "sha256sum" in args:
    print("f00d  /opt/ossl/bin/tlsbench")
elif "bench" in args:
    sys.exit(int(os.environ.get("BENCH_STATUS", "0")))
elif args[0] == "cp":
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
    return tmp_path


def _calls(host: Path) -> list[tuple[list[str], str | None]]:
    log = host / "log"
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def _run(host: Path, *arguments: str) -> tuple[int, dict | None]:
    """Return the exit code and the host information given to ``bench``, if it ran."""
    status = run_benchmark.main([*arguments, "--out", str(host / "results")])
    bench = [args for args, _ in _calls(host) if "bench" in args]
    return status, json.loads(bench[0][bench[0].index("--host-info") + 1]) if bench else None


def test_the_lab_is_built_from_the_commit_that_is_recorded(host: Path) -> None:
    status, info = _run(host, "--reps", "5")
    assert status == 0
    [(up, built)] = [call for call in _calls(host) if call[0][0] == "up"]
    assert {"--build", "--wait", "gateway", "client"} <= set(up)
    assert built == REVISION
    assert (info["git_revision"], info["image_revision"]) == (REVISION, REVISION)
    assert info["git_uncommitted_changes"] is False
    assert info["image_ids"] == {
        "pqc-gateway:base": "sha256:container-gateway",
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


def test_host_information_cannot_be_replaced(host: Path) -> None:
    assert _run(host, "--host-info={}") == (2, None)
