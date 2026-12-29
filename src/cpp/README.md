# `src/cpp` — measurement utility

`tlsbench.c` performs one TLS 1.3 handshake per attempt and measures elapsed
time, CPU time on both endpoints, TLS bytes and the negotiated group. Metric
boundaries are in [`docs/methodology.md`](../../docs/methodology.md).

The gateway image builds it with CMake against its own OpenSSL, never the
host's. In the running lab:

```bash
docker compose -f docker/docker-compose.yml exec client tlsbench client --host gateway --port 4435 --server-name gateway --cafile /run/pqc-trust/ca.crt --group X25519MLKEM768
```

The client prints one JSON object and exits with 0 on success, 1 on a failed
connection and 2 on a usage or setup error.

The `worker` mode takes the same options without `--group` and makes one attempt
for each group name read from standard input. `bench` uses it.

No custom cryptography: everything goes through libssl and the providers.
