"""One verified TLS 1.3 connection to the lab server through ``openssl s_client``.

This checks negotiation and server identity. It does not measure anything.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from collections.abc import Sequence

from pqc_gateway import profiles

# The groups the lab server accepts (ADR-0003).
GROUPS = (
    "x25519",
    "X25519MLKEM768",
    "x25519_bikel1",
    "x25519_hqc1",
    "x448",
    "x448_mlkem768",
    "x448_bikel3",
    "x448_hqc3",
    "secp384r1",
    "p384_mlkem768",
    "p384_bikel3",
    "p384_hqc3",
    "secp521r1",
    "p521_mlkem1024",
    "p521_bikel5",
    "p521_hqc5",
)

# s_client reports the group in one of three forms:
#   Negotiated TLS1.3 group: X25519MLKEM768     (KEM groups)
#   Peer Temp Key: X25519, 253 bits             (X25519, X448)
#   Peer Temp Key: ECDH, secp384r1, 384 bits    (NIST curves)
_GROUP_LINE = re.compile(
    r"^(?:Negotiated TLS1\.3 group: |Peer Temp Key: (?:ECDH, )?)([A-Za-z0-9_]+)",
    re.MULTILINE,
)


def negotiated_group(output: str) -> str | None:
    """Return the group reported by ``s_client``, or ``None`` if there is none."""
    match = _GROUP_LINE.search(output)
    return match.group(1) if match else None


def failures(
    returncode: int, output: str, expected: str | Sequence[str], server_name: str
) -> list[str]:
    """Return why the connection does not meet the check; empty means it does.

    ``expected`` is the group, or the groups, any of which may be negotiated.
    """
    allowed = (expected,) if isinstance(expected, str) else tuple(expected)
    problems = []
    if returncode != 0:
        problems.append(f"s_client exited with status {returncode}")
    if not re.search(r"^New, TLSv1\.3, ", output, re.MULTILINE):
        problems.append("TLS 1.3 was not negotiated")
    if not re.search(r"^Verification: OK$", output, re.MULTILINE):
        problems.append("the certificate was not verified")
    if not re.search(rf"^Verified peername: {re.escape(server_name)}$", output, re.MULTILINE):
        problems.append(f"the server name {server_name} was not verified")
    found = negotiated_group(output)
    if found is None:
        problems.append("no negotiated group was reported")
    elif found.lower() not in {group.lower() for group in allowed}:
        problems.append(f"negotiated group {found}, expected {' or '.join(allowed) or 'none'}")
    return problems


def command(group: str, host: str, port: int, server_name: str, cafile: str) -> list[str]:
    """Build the ``s_client`` command. Only ``cafile`` is trusted."""
    return [
        "openssl", "s_client",
        "-connect", f"{host}:{port}",
        "-servername", server_name,
        "-verify_hostname", server_name,
        "-verify_return_error",
        "-CAfile", cafile,
        "-no-CApath",
        "-no-CAstore",
        "-tls1_3",
        "-groups", group,
    ]


def backend_answer(output: str) -> dict | None:
    """Return the backend's JSON from an HTTP 200 reply in ``output``, or ``None``."""
    _, found, reply = output.partition("HTTP/1.1 200 OK")
    body = re.search(r"^\{.*\}", reply, re.MULTILINE)
    if not found or body is None:
        return None
    try:
        return json.JSONDecoder().raw_decode(body.group())[0]
    except ValueError:
        return None


def run(
    offer: str,
    host: str,
    port: int,
    server_name: str,
    cafile: str,
    timeout: float = 10,
    profile: profiles.Profile | None = None,
    http: bool = False,
) -> int:
    """Connect once, print the outcome and return the exit code.

    ``offer`` is the client's group list, in its order of preference. With a
    ``profile``, the negotiated group must also be one its policy allows. With
    ``http``, send a GET and require the synthetic backend's reply.
    """
    offered = offer.split(":")
    expected = profile.allowed(offered) if profile else offered
    arguments = command(offer, host, port, server_name, cafile)
    request = ""
    if http:
        # Keep reading after the request is sent, until the server closes.
        arguments.append("-ign_eof")
        request = f"GET / HTTP/1.1\r\nHost: {server_name}\r\nConnection: close\r\n\r\n"
    try:
        result = subprocess.run(
            arguments,
            input=request,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        print(f"FAIL {offer}: {error}", file=sys.stderr)
        return 1
    problems = failures(result.returncode, result.stdout, expected, server_name)
    if profile and not expected:
        problems.append(f"profile {profile.name} allows none of the offered groups")
    answer = backend_answer(result.stdout) if http else None
    found_group = negotiated_group(result.stdout)
    if http and answer is None:
        status = re.search(r"^HTTP/1\.1 (.+?)\r?$", result.stdout, re.MULTILINE)
        problems.append(f"no backend reply ({status.group(1) if status else 'no HTTP response'})")
    elif http and str(answer.get("tls_group")).lower() != str(found_group).lower():
        problems.append(f"the backend was told group {answer.get('tls_group')}")
    if problems:
        print(f"FAIL {offer}: {'; '.join(problems)}", file=sys.stderr)
        print(result.stderr.strip(), file=sys.stderr)
        return 1
    found = negotiated_group(result.stdout)
    group = next(name for name in offered if name.lower() == found.lower())
    policy = f" ({profiles.kind(group)}), allowed by profile {profile.name}" if profile else ""
    print(f"OK TLS 1.3, certificate and name {server_name} verified, group {group}{policy}")
    if answer:
        print(f"backend: {json.dumps(answer)}")
    return 0
