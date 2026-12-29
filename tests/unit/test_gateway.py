"""Check the gateway's client and backend logic, without Docker or a server."""

import json

from pqc_gateway import backend, check

REPLY = 'Verification: OK\nHTTP/1.1 200 OK\r\nContent-Type: application/json\r\n\r\n'


def test_backend_reports_the_group_and_its_kind() -> None:
    assert backend.reply("X25519MLKEM768")["tls_group_kind"] == "hybrid"
    assert backend.reply("X25519")["tls_group_kind"] == "classical"
    assert backend.reply(None) == {
        "service": backend.SERVICE, "tls_group": None, "tls_group_kind": None,
    }


def test_the_backend_reply_is_read_after_the_handshake_report() -> None:
    answer = backend.reply("x448")
    output = REPLY + json.dumps(answer) + "closed\n"
    assert check.backend_answer(output) == answer


def test_an_error_page_is_not_a_backend_reply() -> None:
    assert check.backend_answer("HTTP/1.1 502 Bad Gateway\r\n\r\n<html></html>") is None
    assert check.backend_answer("Verification: OK\n{}") is None
    assert check.backend_answer(REPLY + "{not json}") is None
