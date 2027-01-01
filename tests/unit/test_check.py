"""Check how the lab connection is verified, without Docker or a server."""

import re
from pathlib import Path

import pytest

from pqc_gateway import check, profiles

ROOT = Path(__file__).resolve().parents[2]
GOOD = """New, TLSv1.3, Cipher is TLS_AES_256_GCM_SHA384
Verification: OK
Verified peername: gateway
"""


@pytest.mark.parametrize(
    ("group", "line"),
    [
        ("X25519MLKEM768", "Negotiated TLS1.3 group: X25519MLKEM768"),
        ("x25519", "Peer Temp Key: X25519, 253 bits"),
        ("secp384r1", "Peer Temp Key: ECDH, secp384r1, 384 bits"),
    ],
)
def test_each_group_report_format_is_accepted(group: str, line: str) -> None:
    assert check.failures(0, f"{GOOD}{line}\n", group, "gateway") == []


@pytest.mark.parametrize(
    "line",
    ["", "Negotiated TLS1.3 group: <NULL>", "Peer Temp Key: X25519, 253 bits"],
)
def test_missing_or_different_group_fails(line: str) -> None:
    assert check.failures(0, f"{GOOD}{line}\n", "X25519MLKEM768", "gateway")


@pytest.mark.parametrize("missing", GOOD.splitlines())
def test_each_tls_and_identity_condition_is_required(missing: str) -> None:
    output = GOOD.replace(missing + "\n", "") + "Negotiated TLS1.3 group: x25519_hqc1\n"
    assert check.failures(0, output, "x25519_hqc1", "gateway")


def test_command_trusts_only_the_given_ca() -> None:
    args = check.command("x25519", "gateway", 4433, "gateway", "/trust/ca.crt")
    assert {"-verify_return_error", "-no-CApath", "-no-CAstore", "-tls1_3"} <= set(args)
    assert args[args.index("-verify_hostname") + 1] == "gateway"
    assert args[args.index("-CAfile") + 1] == "/trust/ca.crt"


def test_server_groups_match_the_client_and_the_methodology() -> None:
    script = (ROOT / "docker" / "start-tls-server.sh").read_text(encoding="utf-8")
    lists = {
        name: ":".join(
            re.findall(rf"^{name}=(?:\${name}:)?(.+)$", script, re.MULTILINE)
        ).split(":")
        for name in ("classical", "hybrid")
    }
    assert sorted(lists["classical"] + lists["hybrid"]) == sorted(check.GROUPS)
    assert sorted(lists["classical"]) == sorted(["x25519", "x448", "secp384r1", "secp521r1"])
    assert list(profiles.load()["strict-all"].groups) == lists["hybrid"]

    methodology = (ROOT / "docs" / "methodology.md").read_text(encoding="utf-8")
    rows = re.findall(r"^\| (?:X25519|X448|P-384|P-521) \|(.+)\|$", methodology, re.MULTILINE)
    documented = [name for row in rows for name in re.findall(r"`([^`]+)`", row)]
    assert documented == list(check.GROUPS)


def test_profiles_use_compared_groups_on_their_own_ports() -> None:
    known = profiles.load()
    assert list(known) == ["strict-all", "strict-standard", "compatible", "strict-code"]
    ports = [profile.port for profile in known.values()]
    assert len(set(ports)) == len(ports)
    assert not {4433, 4435} & set(ports)
    for name, profile in known.items():
        assert set(profile.groups) <= set(check.GROUPS)
        kinds = {profiles.kind(group) for group in profile.groups}
        assert kinds == ({"hybrid", "classical"} if name == "compatible" else {"hybrid"})
    assert known["strict-code"].groups == tuple(
        group for group in check.GROUPS if "bikel" in group or "hqc" in group
    )


def test_an_earlier_level_wins_over_the_client_order() -> None:
    known = profiles.load()
    compatible = known["compatible"]
    assert compatible.allowed(["x25519", "X25519MLKEM768"]) == ("X25519MLKEM768",)
    assert compatible.allowed(["x25519"]) == ("x25519",)
    assert compatible.allowed(["x448"]) == ()
    assert known["strict-standard"].allowed(["x25519"]) == ()


def test_any_of_several_expected_groups_passes() -> None:
    output = GOOD + "Negotiated TLS1.3 group: x25519_hqc1\n"
    assert check.failures(0, output, ["x25519_bikel1", "x25519_hqc1"], "gateway") == []
    assert check.failures(0, output, [], "gateway")
