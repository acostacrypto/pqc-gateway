"""Check the gateway's client and backend logic, without Docker or a server."""

import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from pqc_gateway import backend, check, profiles

REPLY = 'Verification: OK\nHTTP/1.1 200 OK\r\nContent-Type: application/json\r\n\r\n'


def test_backend_reports_the_group_and_its_kind() -> None:
    assert backend.reply("X25519MLKEM768")["tls_group_kind"] == "hybrid"
    assert backend.reply("X25519")["tls_group_kind"] == "classical"
    assert backend.reply(None) == {
        "service": backend.SERVICE, "tls_group": None, "tls_group_kind": None,
    }


@pytest.mark.parametrize("group", ["prime256v1", "secp256r1", "ffdhe2048", "0x11ec", ""])
def test_a_group_that_is_not_listed_is_never_called_hybrid(group: str) -> None:
    assert profiles.kind(group) == "unknown"


def test_every_compared_group_is_known() -> None:
    kinds = [profiles.kind(group) for group in check.GROUPS]
    assert kinds == ["classical", "hybrid", "hybrid", "hybrid"] * 4


def test_the_backend_answers_over_http_with_the_group_it_was_told() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), backend.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        request = urllib.request.Request(
            f"http://127.0.0.1:{server.server_port}/", headers={"X-TLS-Group": "x25519_hqc1"}
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(request, timeout=10) as answer:
            assert answer.status == 200
            assert json.load(answer) == backend.reply("x25519_hqc1")
    finally:
        server.shutdown()
        server.server_close()


def test_the_backend_reply_is_read_after_the_handshake_report() -> None:
    answer = backend.reply("x448")
    output = REPLY + json.dumps(answer) + "closed\n"
    assert check.backend_answer(output) == answer


def test_an_error_page_is_not_a_backend_reply() -> None:
    assert check.backend_answer("HTTP/1.1 502 Bad Gateway\r\n\r\n<html></html>") is None
    assert check.backend_answer("Verification: OK\n{}") is None
    assert check.backend_answer(REPLY + "{not json}") is None
