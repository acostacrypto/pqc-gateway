"""Check the Compose build graph without building images."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

COMPOSE_FILE = Path(__file__).resolve().parents[2] / "docker" / "docker-compose.yml"


def test_client_build_uses_the_gateway_build_target() -> None:
    docker = shutil.which("docker")
    if not docker:
        pytest.skip("Docker CLI is not installed")

    compose = [docker, "compose"]
    help_result = subprocess.run(
        [*compose, "build", "--help"], capture_output=True, text=True, timeout=15
    )
    if help_result.returncode != 0 or "--print" not in help_result.stdout:
        pytest.skip("Docker Compose must support build --print")

    result = subprocess.run(
        [*compose, "-f", str(COMPOSE_FILE), "build", "--print", "client"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    targets = json.loads(result.stdout)["target"]
    client = targets["client"]
    base_alias = client.get("args", {}).get("BASE_IMAGE")
    assert base_alias, "The client must use a named build context as its base"
    assert client.get("contexts", {}).get(base_alias) == "target:gateway"
    assert "gateway" in targets
