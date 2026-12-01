"""Offline regression checks for the gateway base image pin."""

import re
from pathlib import Path

DOCKERFILE = Path(__file__).resolve().parents[2] / "docker" / "Dockerfile.gateway"


def test_gateway_defaults_to_a_digest_pinned_official_ubuntu() -> None:
    instructions = DOCKERFILE.read_text(encoding="utf-8").splitlines()
    base_args = [line for line in instructions if line.startswith("ARG BASE_IMAGE=")]

    assert len(base_args) == 1
    assert re.fullmatch(
        r"ARG BASE_IMAGE=docker\.io/library/ubuntu:24\.04@sha256:[0-9a-f]{64}",
        base_args[0],
    )
    assert instructions.index(base_args[0]) < next(
        index for index, line in enumerate(instructions) if line.startswith("FROM ")
    )


def test_both_gateway_stages_use_the_shared_base_image() -> None:
    instructions = DOCKERFILE.read_text(encoding="utf-8").splitlines()
    assert [line.split() for line in instructions if line.startswith("FROM ")] == [
        ["FROM", "${BASE_IMAGE}", "AS", "builder"],
        ["FROM", "${BASE_IMAGE}", "AS", "runtime"],
    ]
