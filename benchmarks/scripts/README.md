# `benchmarks/scripts` — measurement utilities

`run_benchmark.py` runs `pqc_gateway.cli bench` in the running lab, adds the
Git revision, image IDs and Docker version to the metadata, and copies the
results to `benchmarks/results/`. See the
[experimental methodology](../../docs/methodology.md).

`analyze.py` summarises one run CSV: medians, IQR, success counts, differences
from each family's classical group, limits of validity and an SVG chart. It
needs only Python.
