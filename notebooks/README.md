# `notebooks` — result analysis

Jupyter notebooks with the benchmarking analysis: plots, median/IQR, group
combination comparison and discussion of threats to validity.

## Conventions

- **Yes to code, no to heavy outputs**: notebooks are versioned as source
  code; exported HTML and checkpoints stay out (`.gitignore`).
- Reproducibility: notebooks must run from scratch from the CSVs published as
  artifacts, with no undocumented local data.
- Every figure quoted outside the notebook links to the exact run that
  produced it (commit and stack metadata).
- A null or negative result is documented like a positive one.

## Planned

Start with the `X25519` vs. `X25519MLKEM768` reference run. Extend the
analysis once additional groups have been selected and measured. Use
the criteria in the [experimental methodology](../docs/methodology.md).
