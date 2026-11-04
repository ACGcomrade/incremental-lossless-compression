# ReferenceDelta

Investigate how choosing shared references affects the complete storage cost of lossless data representations, including the cost of selecting and storing references.

## Status

Phase 1 studies **offline batches**. The raw-difference pilot is implemented: 110 batches, five methods, exact-recovery checks, and size/Hamming-cost analysis. All three reference methods produce fixed-length archives under the current format; smaller Hamming cost does not yet give smaller files.

Remaining Phase 1 work:

1. Complete encoding/decoding time, memory, and delivery-cost analysis.
2. Design a common difference encoding whose length can depend on content; define its format, recovery, and costs.
3. Run new comparisons, fix the protocol for fresh confirmation batches, and write the Phase 1 report with findings, limitations, and information-theoretic interpretation.

Online reference updates belong to Phase 2. See the [project goal](docs/PROJECT_GOAL_V0.1.md).

## Reading and code

- [Mathematical method](docs/PHASE1_MATHEMATICAL_METHOD.md), [data model](docs/PHASE1_DATA_DEFINITION.md), and [codec costs](docs/PHASE1_CODEC_DEFINITION.md).
- [Experiment outline](experiment/PHASE1_EXPERIMENT_DRAFT_V1.md), [archive format](experiment/PHASE1_ARCHIVE_FORMAT.md), and [run settings](experiment/PHASE1_RUN_SETTINGS.md).
- [01: worked examples](notebooks/01_phase1.ipynb) and [02: pilot analysis](notebooks/02_phase1_analysis.ipynb).
- [Implementation](src/reference_delta/) and [tests](tests/).

## Reproduce

Use a POSIX shell with `curl` and network access for setup. The bootstrap installs project-local uv, Python 3.13, locked dependencies, and a Jupyter kernel.

```sh
./scripts/bootstrap.sh
./scripts/uv run --locked python -m pytest -q
./scripts/uv run --locked python -m reference_delta.pilot
./scripts/uv run --locked jupyter lab
```

The pilot reads [phase1-pilot.json](experiment/phase1-pilot.json) and saves each run under `experiment/results/pilot/<run_id>/`. It retains raw input files, per-batch JSON reports, configuration, and source snapshots. For a single-batch check, run `./scripts/uv run --locked python -m reference_delta.runner`.

In Jupyter, select **Python (ReferenceDelta)**. Set `RUN_ID` in notebook 02 to your new run directory name, then restart the kernel and run all cells. Its saved tables and plots show the reviewed pilot; a fresh checkout requires generating a local run before re-executing that notebook. Input generation is seeded; timing and memory measurements may vary across runs and environments.

## Versioned files

Source, tests, definitions, configurations, `uv.lock`, and reviewed notebooks belong in Git. Local environments, caches, editor settings, secret files, and generated result directories are ignored. Full run records remain local because they include runtime diagnostics; notebooks retain reviewed numerical outputs and plots using relative paths.
