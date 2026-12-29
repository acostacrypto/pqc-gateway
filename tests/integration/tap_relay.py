"""Count one handshake's TLS record bytes on the wire, independently of OpenSSL.

Runs inside the client container: relays ``tlsbench client`` to the lab server
and prints one JSON object with the client's result and the relayed counts.

The client's first encrypted record (type 23) is its Finished. Everything the
server sent before the relay forwards that record belongs to the handshake.
"""

import json
import select
import socket
import subprocess
import sys
import time


def finished_end(data: bytes) -> int | None:
    """Return the offset after the first complete type 23 record, if present."""
    offset = 0
    while len(data) >= offset + 5:
        end = offset + 5 + int.from_bytes(data[offset + 3 : offset + 5], "big")
        if len(data) < end:
            return None
        if data[offset] == 23:
            return end
        offset = end
    return None


def main(group: str, delay: float) -> None:
    listener = socket.create_server(("127.0.0.1", 0))
    listener.settimeout(10)
    client = subprocess.Popen(
        ["tlsbench", "client", "--host", "127.0.0.1",
         "--port", str(listener.getsockname()[1]), "--server-name", "gateway",
         "--cafile", "/run/pqc-trust/ca.crt", "--group", group],
        stdout=subprocess.PIPE,
        text=True,
    )
    downstream, _ = listener.accept()
    upstream = socket.create_connection(("gateway", 4435), timeout=10)
    from_client = b""
    from_server = 0
    counts = None
    delayed_server = False
    while True:
        ready, _, _ = select.select([downstream, upstream], [], [], 10)
        if not ready:
            raise TimeoutError("relay idle")
        source = ready[0]
        chunk = source.recv(65536)
        if not chunk:
            break
        if source is upstream:
            if not delayed_server:
                time.sleep(delay)  # inside the client's elapsed time
                delayed_server = True
            from_server += len(chunk)
            downstream.sendall(chunk)
            continue
        if counts is None:
            from_client += chunk
            end = finished_end(from_client)
            if end is not None:
                counts = {"client_to_server": end, "server_to_client": from_server}
                time.sleep(delay)  # inside the server's SSL_accept
        upstream.sendall(chunk)
    downstream.close()
    upstream.close()
    output, _ = client.communicate(timeout=10)
    print(json.dumps({"client": json.loads(output), "wire": counts}))


if __name__ == "__main__":
    main(sys.argv[1], float(sys.argv[2]))
