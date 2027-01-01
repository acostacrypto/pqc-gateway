# `notebooks` — exploratory analysis

There are no notebooks. The analysis of a run, including the comparison of two
runs, is [`benchmarks/scripts/analyze.py`](../benchmarks/scripts/README.md),
which needs only Python and is covered by tests.

Notebooks are for exploration beyond it. A figure that is published moves into
`analyze.py` first. Notebooks must run from scratch on published CSVs, and are
committed without exported HTML or checkpoints (`.gitignore`).
