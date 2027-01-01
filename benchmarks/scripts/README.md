# `benchmarks/scripts` — measurement utilities

`run_benchmark.py` builds and starts the lab from the current commit, checks that
the running containers have that revision, runs `pqc_gateway.cli bench` and copies
the results to `benchmarks/results/`. It adds the Git revision, image IDs and
Docker version to the metadata. See the
[experimental methodology](../../docs/methodology.md).

`analyze.py` summarises one run CSV: medians, IQR, success counts, differences
from each family's classical group, limits of validity and an SVG chart. It
needs only Python.
