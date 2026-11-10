# Phase 1 — Confirmation Protocol

Updated: 2026-11-10. This protocol is specified before generating the stage 2
confirmation batches. It defines the planned run and analysis, not results.

## 1. Purpose and scope

Check the pilot's reference-selection findings on fresh inputs under the
same source model, dimensions, and eight codecs. The finer probability grid
also describes behavior between the previously tested points. The primary
comparison below is the only comparison with a predefined decision rule;
the remaining comparisons are descriptive.

The [experiment plan](PHASE1_EXPERIMENT_DRAFT_V1.md) requires a fixed
protocol and implementation version before fresh confirmation batches.
This run follows that requirement. Final interpretation, the Phase 1
summary, and the Phase 2 outlook remain for discussion after inspection.

## 2. Fixed configuration and measurement

The configuration is [phase1-confirmation.json](phase1-confirmation.json).

| Setting | Fixed value |
|---|---|
| Source | Shared fair template with independent Bernoulli flips, as in the [data definition](../docs/PHASE1_DATA_DEFINITION.md) |
| Dimensions | $B=31$ records, $n=2048$ bits per record |
| Probability grid | $p=k/100$, $k=0,\ldots,50$ |
| Independent batches | $N=50$ at each of the $51$ probability values |
| Input generator | NumPy PCG64; root seed $20261102$, stage ID $2$ |
| Seed identity | `[root_seed, stage_id, k, batch_index, component_id]`; template component $0$, flips component $1$ |
| Batch order | `shuffled_p_blocks`, seed $20261110$ |
| Zlib | Level 6, wbits 15, default strategy, no preset dictionary |
| Warmup | One encoding and decoding call per batch and method |
| Timing | Five repetitions, separate encoding/decoding measurements, `perf_counter_ns`; rotate method order by repetition index |
| Memory | One separate, untimed pass per direction and method; input payload plus peak newly traced allocations |

Use these eight methods in the existing configuration order: `raw`, `zlib`,
`first`, `best_observed`, `majority`, `first_zlib`, `best_observed_zlib`,
`majority_zlib`. Keep the [original archive formats](PHASE1_ARCHIVE_FORMAT.md)
and [zlib-difference format](PHASE1_ZLIB_DIFFERENCE_FORMAT.md), including
their reference rules, tie rules, packing, and strict recovery checks.

Each block fixes one `batch_index` and visits all $51$ probability values
in a shuffled order. The schedule is generated from its fixed seed before
measurement and does not depend on observed results. Every method receives
the same ordered matrix within a batch. Stage 2 gives fresh inputs at all
points, including the eleven probability values shared with stage 1.

There are $2{,}550$ independent batches, $20{,}400$ batch–method results,
and $102{,}000$ timing records. Each timing record contains both an encoding
and a decoding reading. Repeated timings are not additional input samples.

## 3. Primary comparison and decision rule

At $p=0.10$, compare the complete archive bytes from `majority_zlib` and
direct-input `zlib` on each of the $N=50$ shared batches. Define

$$
D_t=\lvert A_{\mathrm{majority\_zlib},t}\rvert_{\mathrm{bytes}}
    -\lvert A_{\mathrm{zlib},t}\rvert_{\mathrm{bytes}},
\qquad
\bar D=\frac1N\sum_{t=0}^{N-1}D_t.
$$

The primary claim is a negative mean paired difference: reference
preprocessing with the majority rule reduces complete archive size at
this probability under the declared model and settings.

Construct a nominal two-sided $95\%$ percentile bootstrap interval for
$\bar D$. Draw $10{,}000$ resamples, each containing $N$ paired differences
sampled with replacement. Compute each resample's mean and use quantiles
$0.025$ and $0.975$ with NumPy `method="linear"`.

Use `Generator(PCG64(SeedSequence([20261111, 10, 0])))` for this primary
bootstrap. The value $10$ is the numerator in $p=10/100$, and comparison
index $0$ identifies the primary pair. Resample the paired differences,
not the methods independently and not the five timing repetitions.

- Upper interval endpoint below zero: evidence supports the primary claim.
- Lower interval endpoint above zero: evidence points in the opposite direction.
- Interval includes or touches zero: the primary result is inconclusive.

This rule concerns one comparison at one probability. It does not establish
a simultaneous claim over the full grid or a universal advantage.

## 4. Descriptive secondary comparisons

Report archive means and sample SDs for all eight methods at each $p$.
Retain expansions, equal lengths, and reversals. Compare the original and
compressed-difference reference rules, raw storage, and direct zlib.

At $p=0.10$, report these four paired archive-size comparisons. Only row
$0$ uses the decision rule in Section 3; the other intervals are descriptive.

| Comparison index | Paired difference: first method minus second |
|---:|---|
| $0$ | `majority_zlib` minus `zlib` — primary |
| $1$ | `majority_zlib` minus `first_zlib` |
| $2$ | `best_observed_zlib` minus `first_zlib` |
| $3$ | `majority_zlib` minus `best_observed_zlib` |

For comparison index $j$, use the same bootstrap procedure with
`Generator(PCG64(SeedSequence([20261111, 10, j])))`. These four intervals
have no familywise or simultaneous coverage claim. Elsewhere on the grid,
paired size differences and any crossings are descriptive; report crossing
intervals between adjacent tested values, not a universal threshold.

For timing, first take the saved median of five readings within a batch,
then report the mean and sample SD across its $N$ batch medians. Report
encoding and decoding separately. Time ratios compare these means, not
the mean of per-batch ratios. Report partial-memory means, SDs, and paired
differences separately from archive size. These secondary resource results
have no binary inferential decision rule.

Compare total Hamming distance with complete archive length without treating
the former as a compression guarantee. Compare mean archive bits with the
source-model batch entropy $H(X)$ as a descriptive benchmark. Keep all
model and measurement limitations explicit.

## 5. Batch-count planning

The stage 1 pilot was used only for planning, not pooled into confirmation.
Across its eleven probability values and the four paired size comparisons
listed above, the largest observed sample SD was $61.312406$ bytes, for
`best_observed_zlib` minus `first_zlib` at $p=0.15$.

An approximate pointwise $95\%$ mean-interval half-width target of $20$
bytes gives this planning calculation:

$$
N_{\mathrm{planning}}
=\left\lceil\left(\frac{1.96\cdot61.312406}{20}\right)^2\right\rceil
=37.
$$

Round this planning value to $40$ and allocate a budget margin to fix
$N=50$ before generation. At the largest pilot SD, the normal approximation
then suggests a half-width of about $17.0$ bytes. This is a planning
approximation, not a guarantee for new probabilities, bootstrap intervals,
or simultaneous coverage. The finer grid improves probability resolution;
the additional batches improve estimation at each point. Sample SD still
describes batch variation and need not decrease when $N$ increases.

## 6. Freezing, execution, and stopping

Before generating confirmation inputs, retain this protocol, the exact
configuration, and the implementation source snapshot with their hashes.
Record Python, NumPy, zlib, and implementation versions with the run.
Keep implementation checks and smoke-test inputs separate from the planned
confirmation batches. Do not change the protocol in response to observed
confirmation results.

Stop after the fixed $50$ batches at every configured probability; do not
add batches, change seeds, or rerun to obtain a favorable conclusion.
Preserve input identities, complete reports, errors, and incomplete runs.
Any failure, interruption, implementation repair, or restart must be
recorded. Resolve recovery failures before making compression claims;
do not silently replace failed or unfavorable observations. Any necessary
deviation from the frozen protocol must be disclosed with the results.

## 7. Delivery and reporting boundaries

Decoder package $P$ contains the complete `reference_delta/__init__.py`
and `reference_delta/codecs.py` files from the frozen implementation.
Record their actual lengths and hashes. Python, NumPy, the standard library,
and method choice are pre-shared; outer packaging contributes zero bytes.
Do not reuse a historical package size without checking the frozen files.

For one archive, count $\lvert P\rvert_{\mathrm{bytes}}$ plus the complete
archive length. For the full collection from one method, count one copy of
$P$ plus all $2{,}550$ archive lengths. Label the equal allocation of $50$
archives at each probability. These totals describe this collection rather
than an arbitrary distribution of delivered data. Any differently weighted
delivery scenario must be labeled separately and remain descriptive.

Keep stage 0, stage 1, and confirmation results separate. Align comparisons
by actual $p$, not by the integer grid index $k$, which changes meaning
between the $0.05$ and $0.01$ grids. The planned final notebook may retain
the confirmation data and direct observations first; overall conclusions,
remaining limitations, and the Phase 2 outlook follow their review.
