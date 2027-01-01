# Integration tests

Without a Docker daemon, `pytest` runs two of these files:

- `test_compose_build.py` checks that the client build uses the gateway build
  target as its base. It needs a Docker Compose CLI with `build --print`.
- `test_source_archives.py` runs the download steps of the gateway image on local
  archives, and checks that a tampered OpenSSL or nginx archive is rejected.

The others build the images and run them, and need `PQC_LAB_TEST=1`:

- `test_tls_lab.py`: the 16 groups, the policy profiles, the identity checks, the
  measurements of `tlsbench` against a relay (`tap_relay.py`), and a benchmark run.
- `test_proxy.py`: the gateway with each profile, its isolation from the client,
  and where the private keys are.

```bash
PQC_LAB_TEST=1 pytest tests/integration
```
