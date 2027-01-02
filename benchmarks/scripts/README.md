# `benchmarks/scripts` — measurement utilities

`run_benchmark.py` builds and starts the lab from the current commit, checks that
the running containers have that revision, runs `pqc_gateway.cli bench` and copies
the results to `benchmarks/results/`. It adds the Git revision, image IDs,
Docker version and the state of the machine to the metadata, stops the gateway and
backend during the run, can pin server and client (`--server-cpus`,
`--client-cpus`) and restores the lab afterwards. See the
[experimental methodology](../../docs/methodology.md).

`analyze.py` summarises one run CSV: medians, IQR, success counts, the
[paired differences](../../docs/methodology.md#analysis) from each family's
classical group, variability, limits of validity and an SVG chart. With
`--compare OTHER.csv ...` it also compares it with other runs. It needs only
Python.
