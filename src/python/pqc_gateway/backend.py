"""The synthetic HTTP backend behind the gateway (ADR-0005).

It answers every GET with its identity and the TLS group the proxy reports.
"""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from pqc_gateway import profiles

SERVICE = "pqc-gateway synthetic backend"


def reply(group: str | None) -> dict[str, str | None]:
    """Build the response for a request forwarded with ``group``."""
    return {
        "service": SERVICE,
        "tls_group": group,
        "tls_group_kind": profiles.kind(group) if group else None,
    }


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 (name set by http.server)
        answer = reply(self.headers.get("X-TLS-Group"))
        body = json.dumps(answer).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        print(f"request group={answer['tls_group']} ({answer['tls_group_kind']})", flush=True)

    def log_message(self, format: str, *args: object) -> None:
        """The line printed per request is the log."""


def main() -> None:
    # All interfaces of a container that is only on the internal network.
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()  # nosec B104


if __name__ == "__main__":
    main()
