"""One verified TLS 1.3 connection to the lab server through ``openssl s_client``.

This checks negotiation and server identity. It does not measure anything.
"""

from __future__ import annotations

import re
import subprocess
import sys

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


def failures(returncode: int, output: str, group: str, server_name: str) -> list[str]:
    """Return why the connection does not meet the check; empty means it does."""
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
    elif found.lower() != group.lower():
        problems.append(f"negotiated group {found}, expected {group}")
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


def run(
    group: str, host: str, port: int, server_name: str, cafile: str, timeout: float = 10
) -> int:
    """Connect once, print the outcome and return the exit code."""
    try:
        result = subprocess.run(
            command(group, host, port, server_name, cafile),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        print(f"FAIL {group}: {error}", file=sys.stderr)
        return 1
    problems = failures(result.returncode, result.stdout, group, server_name)
    if problems:
        print(f"FAIL {group}: {'; '.join(problems)}", file=sys.stderr)
        print(result.stderr.strip(), file=sys.stderr)
        return 1
    print(f"OK TLS 1.3, certificate and name {server_name} verified, group {group}")
    return 0
