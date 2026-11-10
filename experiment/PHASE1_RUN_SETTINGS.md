# Phase 1 — Pilot Run Settings

Updated: 2026-11-10. The five-method and eight-method pilots are complete. The independent confirmation run is complete under [PHASE1_CONFIRMATION_PROTOCOL.md](PHASE1_CONFIRMATION_PROTOCOL.md); Notebook 04 presents its data, analysis, and Phase 1 summary in Section 13. Phase 2 has not started.

## Constants

Use the agreed B, n, p grid, and batch counts from the [experiment outline](PHASE1_EXPERIMENT_DRAFT_V1.md#pilot-configuration).

| Choice | Value | Purpose |
|---|---|---|
| Root seed | 20261102 | Reproduce inputs; keep fixed across run dates |
| Experiment-set ID | 0 for the five-method pilot; 1 for the eight-method pilot; 2 for confirmation | Separate input streams while retaining reproducibility |
| Generator | NumPy PCG64 via SeedSequence | Create reproducible streams for U and Z |
| Zlib | level 6, wbits 15, default strategy, no preset dictionary | Common settings for direct-input and difference compression |
| Warmup | 1 E-and-D call per batch and method | Reduce first-call effects; exclude from timing statistics |
| Timing | 5 repetitions; save all values and their median | Summarize repeated measurements on the same input |

Each generator uses the SeedSequence key `[root_seed, stage_id, k, batch_index, component_id]`, with component_id=0 for U or 1 for Z. The pilots use k=0,...,10, batch_index=0,...,9, and p=k/20. Confirmation uses k=0,...,50, batch_index=0,...,49, and p=k/100. The identifier `stage_id` selects the experiment set within Phase 1.

NumPy documents combining a root seed with integer identifiers through
`SeedSequence` [1]. The key fields and experiment-set IDs above are the
project's choices for reproducible inputs.

## Configurations

| Configuration | Methods | Experiment-set ID |
|---|---|---:|
| `phase1-pilot.json` | `raw`, `zlib`, `first`, `best_observed`, `majority` | 0 |
| `phase1-zlib-differences.json` | The original five plus `first_zlib`, `best_observed_zlib`, `majority_zlib` | 1 |
| `phase1-confirmation.json` | The same eight methods and codecs | 2 |

Both pilots use $B=31$, $n=2048$, $p=k/20$ for $k=0,\ldots,10$, and $N=10$
independent batches per $p$. The eight-method pilot completed $110$ batches and
$880$ batch–method results. Five repetitions gave $4{,}400$ timing records,
each containing an encoding and a decoding measurement.
Repeated timings do not add independent inputs.

Confirmation retains the dimensions and codec settings, refines the grid to
$51$ probabilities, and uses $50$ independent batches at each probability.
The completed run has $2{,}550$ batches, $20{,}400$ method results, and
$102{,}000$ timing records. Its batch order is `shuffled_p_blocks`: each
batch-index block visits all probabilities in a seeded permutation. Schedule
seed $20261110$ is independent of the input seed streams; the exact schedule
is archived before generation.

Run the eight-method pilot from the project root:

```sh
./scripts/uv run --locked python -m reference_delta.pilot --config experiment/phase1-zlib-differences.json
```

Run confirmation only when new measurements are intended:

```sh
./scripts/uv run --locked python -m reference_delta.pilot --config experiment/phase1-confirmation.json
```

To reproduce the completed analysis, use Notebook 04's pinned run
`20261110T071818_549793Z` under `experiment/results/confirmation/`.


Keep the stage 0 inputs, reports, and source snapshot. Within stage 1, run
all eight methods on each shared input. Do not substitute archived stage 0
measurements for the five original methods in this paired comparison.

## Flow

1. Generate one X using the [data definition](../docs/PHASE1_DATA_DEFINITION.md); preserve it for every method in the selected configuration.
2. Encode and decode using the [original archive formats](PHASE1_ARCHIVE_FORMAT.md) or the [zlib-difference format](PHASE1_ZLIB_DIFFERENCE_FORMAT.md). Check exact recovery and the applicable size formula. Check majority cost and minimum complete length for best-observed, retaining the earliest candidate on ties. Only raw-difference candidates are guaranteed to have equal lengths.
3. Warm up E and D once per method. Then measure complete E and D separately five times with `perf_counter_ns`; rotate method order left by the repetition index. Include every best-observed trial. Keep generation, file I/O, logging, and external checks outside timing.
4. Save input identities, configuration, recovery status, sizes, Hamming costs, and all timings. Count archive, decoder package $P$, and packaging bytes according to the [cost definition](../docs/PHASE1_CODEC_DEFINITION.md#3-file-and-delivery-sizes); direct delivery has zero packaging bytes.
5. Measure memory separately after validating the profiler. Plot the saved results against p; timing repeats do not add independent batches.

Record Python, NumPy, zlib, and implementation versions with each run. Warmup targets already-started execution; it does not guarantee noise-free timing.

## Analysis and saved results

[Notebook 02](../notebooks/02_phase1_analysis.ipynb) records the five-method
pilot. [Notebook 03](../notebooks/03_phase1_delta_codec.ipynb) records the
eight-method pilot. [Notebook 04](../notebooks/04_phase1_confirmation.ipynb)
records confirmation and direct observations. Each analysis selects one saved
run explicitly; the earlier notebooks and saved records remain unchanged.

For each method and $p$, summarize independent batches by their mean and
sample SD (denominator $N-1$). For time, first take the median of five readings
within each batch, then summarize those batch medians. Plot bands describe
between-batch variation. The confirmation primary paired-size comparison uses
the separate bootstrap interval and decision rule fixed in the protocol;
secondary intervals make no simultaneous coverage claim. Align runs by actual
$p$, not by $k$, and do not pool their samples. Raw/zlib Hamming distances
remain not applicable.

Keep full reports, raw input archives, and source snapshots in the ignored `experiment/results/` directory. Version the reviewed numerical outputs and plots embedded in the notebooks. On a new checkout, generate the corresponding local pilot and select its run ID before executing the analysis. Preserve the reviewed raw-difference baseline. For shared delivery, sum archive bytes for one method and add decoder package $P$ once; do not sum per-result delivery totals, which each include a package.

## Memory and decoder delivery

Measure memory in one separate, untimed encode/decode pass per method.
Use fresh tracemalloc sessions for E and D and verify NumPy tracking
with a 1 MiB uint8 allocation. Record input payload bytes and peak new
traced allocations separately. Their sum is a partial working-memory
estimate, not RSS or exact theoretical M.

Decoder package $P$ includes complete copies of reference_delta/__init__.py
and reference_delta/codecs.py, including other functions in those files. Python, NumPy, and the standard library
are preinstalled; the method is a pre-shared protocol choice. Record source
file lengths and hashes. Outer packaging bytes are zero. Each batch–method
result records the single-archive delivery cost: one archive plus one
decoder package $P$. A multi-archive delivery shares decoder package $P$ once.

The runner measures the current source-file lengths and hashes for each run.
New codec code can change $\lvert P\rvert_{\mathrm{bytes}}$. Use the recorded
value for that run; $8{,}365$ bytes describes the reviewed stage 0 source
snapshot and is not a fixed cost for the new methods.


## Confirmation provenance

Before the first confirmation input, save the exact configuration, protocol,
execution schedule, and implementation snapshot with SHA-256 hashes. Each report
records its sequence index. Complete only if coverage is correct and the original
files and archived snapshots remain unchanged. Preserve failed runs and errors;
do not rerun with new seeds to obtain a preferred outcome.

The codec, input generator, timing function, and memory measurement source are
unchanged from the eight-method pilot. The run orchestration and analysis helpers
are versioned in the confirmation snapshot. The decoder package retains its
recorded two-file inventory; analysis tools are not added to $P$.

## References

1. NumPy Developers. [Parallel random number generation](https://numpy.org/doc/stable/reference/random/parallel.html), `SeedSequence` and integer-sequence seeds.
