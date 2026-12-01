# `src/python` — harness and orchestration

Python code for the project: benchmarking orchestration, result analysis and
support scripts.

```
src/python/
└── pqc_gateway/
    ├── __init__.py   # package version
    └── cli.py        # harness CLI (`bench` subcommand)
```

## Usage

```bash
# From the repository root
python -m pip install -e ".[dev]"
python -m pqc_gateway.cli --help
pytest
ruff check .
```

`pyproject.toml` configures `pythonpath` so `pytest` can also find the
package without an editable install.

## Design

- **`bench`** is the entry point for the planned TLS lab experiment. It
  will run the conditions in [the methodology](../../docs/methodology.md)
  and write one CSV row per attempt with separate run metadata.
- OpenSSL performs the handshake. Python orchestrates and records results.
  The current client image has no PyPI runtime dependencies.

## Status

The `bench` subcommand parses arguments and raises `NotImplementedError`
when invoked to run measurements.
