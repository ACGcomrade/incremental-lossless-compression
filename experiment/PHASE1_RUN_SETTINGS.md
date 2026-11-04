# Phase 1 — Pilot Run Settings

Updated: 2026-11-04. Values are stored in [phase1-pilot.json](phase1-pilot.json). The 110-batch raw-difference pilot and size/Hamming-cost analysis are complete; resource-cost analysis remains.

## Constants

Use the agreed B, n, p grid, and batch counts from the [experiment outline](PHASE1_EXPERIMENT_DRAFT_V1.md#pilot-configuration).

| Choice | Value | Purpose |
|---|---|---|
| Root seed | 20261102 | Reproduce inputs; keep fixed across run dates |
| Stage | 0 for pilot | Separate this run from later stages |
| Generator | NumPy PCG64 via SeedSequence | Create reproducible streams for U and Z |
| Zlib | level 6, wbits 15, default strategy, no preset dictionary | One fixed baseline setting |
| Warmup | 1 E-and-D call per batch and method | Reduce first-call effects; exclude from timing statistics |
| Timing | 5 repetitions; save all values and their median | Summarize repeated measurements on the same input |

Each generator uses the SeedSequence key `[root_seed, stage_id, k, batch_index, component_id]`: k=0,...,10, batch_index=0,...,9, and component_id=0 for U or 1 for Z. Generate p as k/20.

## Flow

1. Generate one X using the [data definition](../docs/PHASE1_DATA_DEFINITION.md); preserve it for all five methods.
2. Encode and decode using the [archive formats](PHASE1_ARCHIVE_FORMAT.md). Check exact recovery, predicted lengths, majority cost, and best-observed's earliest tie.
3. Warm up E and D once per method. Then measure complete E and D separately five times with `perf_counter_ns`; rotate method order left by the repetition index. Include every best-observed trial. Keep generation, file I/O, logging, and external checks outside timing.
4. Save input identities, configuration, recovery status, sizes, Hamming costs, and all timings. Count archive, decoder, and packaging bytes according to the [cost definition](../docs/PHASE1_CODEC_DEFINITION.md#3-file-and-delivery-sizes); direct delivery has zero packaging bytes.
5. Measure memory separately after validating the profiler. Plot the saved results against p; timing repeats do not add independent batches.

Record Python, NumPy, zlib, and implementation versions with each run. Warmup targets already-started execution; it does not guarantee noise-free timing.

## Analysis and saved results

[Notebook 02](../notebooks/02_phase1_analysis.ipynb) reads one explicitly selected run. For each p and method, summarize the 10 independent batches by their mean and sample standard deviation (denominator N−1). Size and Hamming-cost plots show mean ± one sample SD; these bars describe between-batch variation, not confidence intervals. Raw/zlib Hamming costs remain not applicable.

Keep full reports, raw input archives, and source snapshots in the ignored `experiment/results/` directory. Version the reviewed numerical outputs and plots embedded in the notebooks. On a new checkout, generate a local pilot and select its run ID before executing the analysis. Preserve this raw-difference baseline when designing the next format and experiment.

## Memory and decoder delivery

Measure memory in one separate, untimed encode/decode pass per method.
Use fresh tracemalloc sessions for E and D and verify NumPy tracking
with a 1 MiB uint8 allocation. Record input payload bytes and peak new
traced allocations separately. Their sum is a partial working-memory
estimate, not RSS or exact theoretical M.

The delivery scheme includes complete copies of reference_delta/__init__.py
and reference_delta/codecs.py. Python, NumPy, and the standard library
are preinstalled; the method is a pre-shared protocol choice. Record source
file lengths and hashes. Outer packaging bytes are zero. Per-row delivery
totals charge one archive plus one decoder package; a multi-archive
delivery shares the decoder package once.
