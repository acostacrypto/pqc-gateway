"""Check the outcome of ``check`` and ``request`` with a stand-in for openssl."""

import json
import os
import sys
from pathlib import Path

import pytest

from pqc_gateway import backend, bench, check, cli

# Answers as s_client does, for the group and HTTP reply in the environment.
OPENSSL = """
import json, os, sys
with open(os.environ["CALL"], "w") as call:
    json.dump({"args": sys.argv[1:], "stdin": sys.stdin.read()}, call)
name = sys.argv[sys.argv.index("-verify_hostname") + 1]
print("New, TLSv1.3, Cipher is TLS_AES_256_GCM_SHA384")
print("Verification: OK")
print(f"Verified peername: {name}")
print(f"Negotiated TLS1.3 group: {os.environ['NEGOTIATED']}")
print(os.environ.get("REPLY", ""))
sys.exit(int(os.environ.get("STATUS", "0")))
"""


@pytest.fixture
def openssl(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    tool = tmp_path / "openssl"
    tool.write_text(f"#!{sys.executable}\n{OPENSSL}")
    tool.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path), prepend=os.pathsep)
    monkeypatch.setenv("CALL", str(tmp_path / "call.json"))
    return tmp_path


def _http(group: str, status: str = "200 OK") -> str:
    return f"HTTP/1.1 {status}\r\n\r\n{json.dumps(backend.reply(group))}"


def test_a_good_connection_succeeds(openssl, monkeypatch, capsys) -> None:
    monkeypatch.setenv("NEGOTIATED", "x25519_hqc1")
    assert cli.main(["check", "--group", "x25519_hqc1"]) == 0
    assert "OK TLS 1.3" in capsys.readouterr().out
    call = json.loads((openssl / "call.json").read_text())
    assert call["args"][call["args"].index("-connect") + 1] == "tls-lab:4433"
    assert call["args"][call["args"].index("-groups") + 1] == "x25519_hqc1"
    assert call["stdin"] == ""


@pytest.mark.parametrize(
    ("negotiated", "status", "reason"),
    [
        ("x25519", "0", "negotiated group x25519, expected X25519MLKEM768"),
        ("X25519MLKEM768", "1", "s_client exited with status 1"),
    ],
)
def test_a_bad_connection_fails(
    openssl, monkeypatch, capsys, negotiated: str, status: str, reason: str
) -> None:
    monkeypatch.setenv("NEGOTIATED", negotiated)
    monkeypatch.setenv("STATUS", status)
    assert cli.main(["check"]) == 1
    assert reason in capsys.readouterr().err


def test_a_missing_openssl_fails(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    assert cli.main(["check"]) == 1
    assert "FAIL" in capsys.readouterr().err


def test_the_profile_decides_between_the_offered_groups(openssl, monkeypatch, capsys) -> None:
    # Both groups were offered, but the policy must pick the hybrid.
    arguments = ["check", "--profile", "compatible", "--offer", "x25519:X25519MLKEM768"]
    monkeypatch.setenv("NEGOTIATED", "x25519")
    assert cli.main(arguments) == 1
    monkeypatch.setenv("NEGOTIATED", "X25519MLKEM768")
    assert cli.main(arguments) == 0
    assert "(hybrid), allowed by profile compatible" in capsys.readouterr().out


def test_a_profile_that_allows_no_offered_group_fails(openssl, monkeypatch, capsys) -> None:
    monkeypatch.setenv("NEGOTIATED", "x25519")
    assert cli.main(["check", "--profile", "strict-standard", "--group", "x25519"]) == 1
    assert "allows none of the offered groups" in capsys.readouterr().err


def test_a_request_needs_the_reply_of_the_backend(openssl, monkeypatch, capsys) -> None:
    monkeypatch.setenv("NEGOTIATED", "X25519MLKEM768")
    monkeypatch.setenv("REPLY", _http("X25519MLKEM768"))
    assert cli.main(["request"]) == 0
    assert backend.SERVICE in capsys.readouterr().out
    assert json.loads((openssl / "call.json").read_text())["stdin"].startswith("GET / HTTP/1.1")

    monkeypatch.setenv("REPLY", "HTTP/1.1 502 Bad Gateway\r\n\r\n<html></html>")
    assert cli.main(["request"]) == 1
    assert "no backend reply (502 Bad Gateway)" in capsys.readouterr().err


def test_the_backend_must_be_told_the_negotiated_group(openssl, monkeypatch, capsys) -> None:
    monkeypatch.setenv("NEGOTIATED", "X25519MLKEM768")
    monkeypatch.setenv("REPLY", _http("x25519"))
    assert cli.main(["request"]) == 1
    assert "the backend was told group x25519" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("arguments", "offer", "host", "port", "http"),
    [
        (["check"], "X25519MLKEM768", "tls-lab", 4433, False),
        (["check", "--profile", "strict-code"], "x25519_bikel1", "tls-lab", 4438, False),
        (["check", "--profile", "strict-code", "--port", "9"], "x25519_bikel1", "tls-lab", 9,
         False),
        (["request"], "X25519MLKEM768", "gateway", 8443, True),
        (["request", "--profile", "strict-code"], "x25519_bikel1", "gateway", 8443, True),
    ],
)
def test_defaults_of_check_and_request(
    monkeypatch, arguments: list[str], offer: str, host: str, port: int, http: bool
) -> None:
    calls = []
    monkeypatch.setattr(check, "run", lambda *args, **options: calls.append((args, options)) or 7)
    assert cli.main(arguments) == 7
    [(args, options)] = calls
    trust = "/run/pqc-gateway-trust/ca.crt" if host == "gateway" else "/run/pqc-trust/ca.crt"
    assert args == (offer, host, port, host, trust)
    assert options["http"] is http
    assert (options["profile"].name if options["profile"] else None) == (
        "strict-code" if "--profile" in arguments else None
    )


def test_bench_uses_the_measurement_server(monkeypatch) -> None:
    calls = []
    monkeypatch.setattr(bench, "run", lambda args: calls.append(args) or 7)
    assert cli.main(["bench"]) == 7
    [args] = calls
    assert (args.host, args.port, args.server_name) == ("tls-lab", 4435, "tls-lab")
    assert (args.reps, args.warmups, args.seed) == (1000, 5, None)


@pytest.mark.parametrize(
    "arguments",
    [["--profile", "missing"], ["--group", "prime256v1"], ["--offer", "x25519:prime256v1"]],
)
def test_unknown_names_are_rejected(arguments: list[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        cli.main(["check", *arguments])
    assert stopped.value.code == 2
