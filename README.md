# ReferenceDelta

Investigate how choosing and updating shared references affects the complete storage cost of lossless data representations, including reference selection, difference encoding, and recovery.

See the [project goal](docs/PROJECT_GOAL_V0.1.md) for the research direction.

## Setup

Use a POSIX shell with `curl` and network access for setup. The bootstrap installs project-local uv, Python 3.13, locked dependencies, and a Jupyter kernel.

```sh
./scripts/bootstrap.sh
./scripts/uv run --locked python -m pytest -q
./scripts/uv run --locked jupyter lab
```

In Jupyter, select **Python (ReferenceDelta)**. Experiment commands and notebook instructions are listed under their corresponding phase.

## Versioned files

Source, tests, definitions, configurations, `uv.lock`, and reviewed notebooks belong in Git. Local environments, caches, editor settings, secret files, and generated result directories are ignored. Full run records remain local because they include runtime diagnostics; notebooks retain reviewed numerical outputs and plots using relative paths.

## Phase 1 — Offline batches

**Status:** Experiments and analysis complete. **Updated:** 2026-11-10.

Compare reference choices on the same complete input batch, using raw packed
differences and zlib-compressed differences. Measure archive size, source
entropy, encoding/decoding time, partial memory, and delivery cost.

Notebook 02 contains the completed
110-batch, five-method raw-difference pilot. Notebook 03 contains the completed
110-batch, eight-method pilot with zlib-compressed differences.

The independent confirmation run is complete under a
[frozen protocol](experiment/PHASE1_CONFIRMATION_PROTOCOL.md): 51 probabilities
from 0.00 through 0.50 at intervals of 0.01, 50 independent batches per probability,
2,550 batches, 20,400 method results, and 102,000 timing records.
Run ID: `20261110T071818_549793Z`.

[Notebook 04](notebooks/04_phase1_confirmation.ipynb) validates the saved records,
presents the complete comparisons and the prespecified primary result, and
summarizes the Phase 1 findings in Section 13. The definitions and notebooks
cite the underlying methods and describe this project's format, implementation,
and experimental work.

### Reading and code

- [Mathematical method](docs/PHASE1_MATHEMATICAL_METHOD.md), [data model](docs/PHASE1_DATA_DEFINITION.md), and [codec costs](docs/PHASE1_CODEC_DEFINITION.md).
- [Experiment outline](experiment/PHASE1_EXPERIMENT_DRAFT_V1.md), [raw-difference format](experiment/PHASE1_ARCHIVE_FORMAT.md), [zlib-difference format](experiment/PHASE1_ZLIB_DIFFERENCE_FORMAT.md), and [run settings](experiment/PHASE1_RUN_SETTINGS.md).
- [01: worked examples](notebooks/01_phase1.ipynb), [02: raw-difference pilot analysis](notebooks/02_phase1_analysis.ipynb), [03: eight-method pilot](notebooks/03_phase1_delta_codec.ipynb), and [04: confirmation](notebooks/04_phase1_confirmation.ipynb).
- [Implementation](src/reference_delta/) and [tests](tests/).

### Reproduce

Run the five-method raw-difference pilot with [phase1-pilot.json](experiment/phase1-pilot.json):

```sh
./scripts/uv run --locked python -m reference_delta.pilot --config experiment/phase1-pilot.json
```

Each pilot run is saved under `experiment/results/pilot/<run_id>/`. It retains raw input files, per-batch JSON reports, configuration, and source snapshots. For a single-batch check, run `./scripts/uv run --locked python -m reference_delta.runner`.

Select the eight-method pilot explicitly:

```sh
./scripts/uv run --locked python -m reference_delta.pilot --config experiment/phase1-zlib-differences.json
```

The independent confirmation configuration is:

```sh
./scripts/uv run --locked python -m reference_delta.pilot --config experiment/phase1-confirmation.json
```

This command launches a full new measurement run; the same configuration
recreates the same inputs. To inspect the completed confirmation, open
Notebook 04 and use its pinned run ID instead. Confirmation runs are saved
under `experiment/results/confirmation/`, with configuration, protocol,
execution schedule, input files, reports, and source snapshots.

The three configurations use experiment-set seed IDs 0, 1, and 2 respectively.
Within each run, every method receives the same ordered input. Keep the prior
runs and their source snapshots intact. Decoder package $P$ is measured from
each run's source files.

### Inspect saved results

Notebook 02 analyzes five-method raw-difference runs: set `RUN_ID` to the
reviewed pilot or a newly generated five-method run, then restart the kernel
and run all cells. Notebooks 03 and 04 use their pinned eight-method run IDs;
Notebook 04 reads saved results without launching measurements.

The saved notebook outputs can be read directly. Re-execution requires the
corresponding local run records; on a fresh checkout, generate the relevant
run and update its run ID in the notebook. Notebook 04 also uses the
eight-method pilot identified by `PILOT_RUN_ID`. Input generation is seeded;
timing and memory measurements may vary across runs and environments.

## Phase 2 — Stream compression

**Status:** Planned.

Study incremental encoding and decoding as records arrive, including reference
updates and residual representations. The stream format, baselines, and
experiments will be defined in this phase.
