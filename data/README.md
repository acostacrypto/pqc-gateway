# `data` — small datasets

Nothing is stored here yet. Benchmark runs are not committed: their CSV and
metadata are attached to releases, and their analysis is in
[`docs/results/`](../docs/results/).

This directory is for **small** datasets worth versioning, such as anonymised
fixtures or parameter tables cited from the literature.

## Rules

- The project's own data is licensed under
  [CC BY 4.0](../docs/results/README.md#licence-of-the-data). A dataset from
  elsewhere states its own licence.
- No keys, certificates or real third-party data (blocked by `.gitignore` and
  by `CONTRIBUTING.md`).
- Wireshark captures: **anonymised** before being added (MAC/IP/hosts).
- Large datasets go to an archive with a DOI, such as Zenodo, not to this
  repository's history.
- Every dataset includes its provenance: how it was generated, with which stack
  version and with which command
  ([methodology](../docs/methodology.md#data-and-reproducibility)).
