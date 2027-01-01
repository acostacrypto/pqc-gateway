# `src/python` — harness and orchestration

The `pqc_gateway` package. It needs only the Python standard library; OpenSSL
performs the handshakes.

| Module | Content |
|---|---|
| `cli.py` | The command line: `check`, `request` and `bench`. |
| `check.py` | One verified TLS 1.3 connection through `openssl s_client`. |
| `bench.py` | The benchmark: drives `tlsbench` and writes CSV and metadata. |
| `profiles.py` | The compared groups and the policy profiles. |
| `backend.py` | The synthetic HTTP backend behind the gateway. |

`check`, `request` and `bench` are meant to run in the lab's `client` container;
see the [root README](../../README.md). To run the benchmark from the host, use
[`benchmarks/scripts/run_benchmark.py`](../../benchmarks/scripts/README.md).

From the repository root:

```bash
python -m pip install -e ".[dev]"
python -m pqc_gateway.cli --help
pytest
ruff check .
```
