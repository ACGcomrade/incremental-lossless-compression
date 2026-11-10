# ReferenceDelta — Phase 1 Experiment Draft v1

Updated: 2026-11-10. Both pilots and the independent confirmation run are complete. Notebook 04 contains the confirmation data, comparisons, and Phase 1 summary in Section 13. Experiments and analysis are complete for the declared offline scope; Phase 2 has not started.

**Context and project work:** delta compression encodes data relative to
a reference [1]. Reversible preprocessing before compression also
appears in PNG filters [2]. Phase 1 defines its own fixed-position XOR
archive layouts and compares reference choices through a controlled,
reproducible experiment. It uses existing compression ideas and zlib; the
specific format, implementation, measurements, and analysis are project work.

**Research question:** for the same input, segmentation, and difference-encoding format, how does reference choice affect complete file size while preserving exact recovery?

**Completed baseline and extension:** the first pilot verified raw-difference recovery, Hamming distances, resource costs, and predicted archive lengths. The second pilot used zlib-compressed differences so complete length could depend on the reference. Notebook 03 records its completed analysis. The subsequent [confirmation protocol](PHASE1_CONFIRMATION_PROTOCOL.md) was fixed before fresh inputs were generated.

**Mathematical basis:** use the [reference-and-difference model and majority theorem](../docs/PHASE1_MATHEMATICAL_METHOD.md). Hold B and n fixed at the pilot settings below; all selectors receive the same ordered matrix. Total difference weight is an intermediate mathematical quantity, not a compression result.

**Raw-difference size result:** every raw-difference reference archive has \(8+\lceil n/8\rceil+\lceil Bn/8\rceil\) bytes. All observed-reference candidates therefore have equal archive lengths; selecting the smallest input row index gives the first record. Best-observed and first-record output the same file. Keep the full candidate-trial procedure and count its work; the selection criterion remains complete file length.

**Stage 0 comparisons:** three reference encoders using the first record, the observed reference producing the shortest complete file, and the majority reference; plus raw storage and direct zlib compression of the same packed input batch. Raw storage uses binary packing, not text characters or one byte per binary element. Each method must account for any framing needed for recovery.

**Data:** the [Bernoulli-flip model](../docs/PHASE1_DATA_DEFINITION.md) covers repeated templates, a template with small random changes, and independent uniform bits. Multiple-template mixtures are deferred.

**Codec and costs:** the [encoding/decoding definition](../docs/PHASE1_CODEC_DEFINITION.md) defines paired encoders/decoders and treats each reference algorithm separately: steps, operation counts, and memory bounds. Report complete archive bytes, decoder package $P$ bytes, and any outer packaging bytes separately. Measure encoding and decoding time separately; retain theoretical buffer bounds and specify the actual memory measurement before execution.

## Pilot configuration

| Setting | Value |
|---|---|
| Rows per batch B | 31 |
| Bits per row n | 2048 (256 bytes) |
| Flip probability p | \(p=k/20,\quad k=0,1,\ldots,10\): 0.00, 0.05, ..., 0.50 |
| Independent batches per p | 10 |
| Total independent batches | \(11\times10=110\) |

Generate the probability grid from integer k rather than repeated floating-point addition. Each batch redraws U and Z, records its seed information, and is shared by every method in the selected configuration. The [run settings](PHASE1_RUN_SETTINGS.md) define the seed scheme, baselines, and timing procedure; [phase1-pilot.json](phase1-pilot.json) stores the stage 0 configuration. [phase1-zlib-differences.json](phase1-zlib-differences.json) retains these dimensions and counts for stage 1. These are pilot counts. Confirmation uses 50 batches at each of 51 probabilities; see the frozen protocol. The raw-difference reference size remains \(8+256+7936=8200\) bytes per batch; this fixed-length prediction does not apply to compressed differences.

## Raw-difference baseline workflow

1. **Use the raw-difference archive format.** The agreed structure is

   \[
   A=\underbrace{\text{necessary header}}_{\text{recovery information}}
   \Vert\underbrace{\text{packed reference}}_{r}
   \Vert\underbrace{\text{difference content}}_{\text{raw packed }\delta}.
   \]

   Here \(\Vert\) means byte concatenation. The [archive format](PHASE1_ARCHIVE_FORMAT.md) specifies the common header, packing, boundaries, and decoding sequence. All three reference methods store the full packed differences directly. Zlib is used only for the direct-input baseline, with its format and settings given in the run settings. No outer recompression is included.

2. **Apply the data and measurement configuration.** Use the pilot configuration and run settings; verify memory profiling during implementation. Every method receives the same ordered X. U and Z are diagnostic information only. Independent batches, not rows or repeated timings, are the units of replication. Segmentation effects remain a separate factor.

3. **Define one complete batch run.** Generate and retain X; run all five methods; decode each archive and compare the recovered bits, dimensions, and order with X; save the configuration, size breakdown, separate encoding/decoding times, memory observations, and recovery status. Reference methods also record J. Retain failures and resolve recovery errors before drawing compression conclusions. Best-observed selection includes every candidate trial in encoding time and returns the already-encoded shortest archive.

4. **Build the environment and verify the implementation.** Establish the Python environment, reusable generator/codec/runner modules, correctness checks, and a notebook for small examples. The decoder must recover from its archive under the declared shared conventions without the original X or generator state.

5. **Run a pilot, then confirmation and analysis.** Use a small pilot to debug and revise the format and settings. Fix the confirmation protocol and implementation version before using fresh batches for confirmation. Analyze paired results on the same X, retaining expansion and ties; distinguish Hamming cost, actual file size, delivery size, time, and memory. Use notebooks to reproduce figures and explanations from saved results.

**Stage 0 comparison plots:** p on the horizontal axis and complete archive bytes on the vertical axis, with one curve for each of the five methods at fixed B and n. The three reference curves must coincide and remain constant; use this as a format check. Plot reference-method Hamming costs separately against p; best-observed and first-record also coincide because they select the same reference. The current plots summarize the 10 independent batches at each p by their mean ± sample SD, as recorded in the [run settings](PHASE1_RUN_SETTINGS.md#analysis-and-saved-results).

## Completed second pilot: eight methods on shared inputs

Use the [zlib-difference format](PHASE1_ZLIB_DIFFERENCE_FORMAT.md) for
`first_zlib`, `best_observed_zlib`, and `majority_zlib`. Retain `raw`, `zlib`,
`first`, `best_observed`, and `majority` in the same run. All eight methods
receive the same ordered matrix for each batch. This pilot is complete;
its saved run is `20261109T221522_649859Z` and it remains separate from confirmation.

Stage 1 uses the existing $B=31$, $n=2048$, eleven $p$ values, ten independent
batches per $p$, and five timing repetitions. Its seed stage is $1$, so its
batches differ from stage 0. Analyze paired differences within stage 1;
archived stage 0 timings and inputs are not paired observations for it.

For every archive, check exact recovery and complete byte length. Record
Hamming cost for all six reference methods. `best_observed_zlib` selects
by the new complete file length and retains the earliest equal-length
candidate. Include all candidate trials in encoding cost. Preserve size
increases as well as savings.

Notebook 03 retains the design and small examples and calls the reusable
module. It contains the completed size, entropy, encoding/decoding time,
partial memory, and delivery comparisons, plots, and interpretation. Measure
decoder package $P$ from that run's source snapshot rather than copying its
historical byte count. Keep notebook 02 and the original pilot intact.

## Completed confirmation and Phase 1 summary

The [confirmation configuration](phase1-confirmation.json) fixes $B=31$,
$n=2048$, $p=k/100$ for $k=0,\ldots,50$, $N=50$, and experiment-set seed ID $2$.
The run `20261110T071818_549793Z` completed all $2{,}550$ batches with $20{,}400$
method results and $102{,}000$ timing records. A seeded schedule visits every
probability once per batch-index block. The stored protocol, configuration,
schedule, and implementation hashes identify the frozen experiment.

[Notebook 04](../notebooks/04_phase1_confirmation.ipynb) presents validated
results, the primary comparison fixed before generation, and descriptive
secondary comparisons. It aligns pilot and confirmation by actual $p$ and
keeps their data separate. Section 13 summarizes the confirmed findings,
the additional low-probability timing observation, and the Phase 2 outlook.
Notebook 04 serves as the Phase 1 report; a duplicate long report is optional.
Stream compression is the next phase, building on this completed offline comparison.

Changing reference length or rearranging the matrix would change this
comparison. A future format must include the description needed to recover
reference boundaries and the original record/bit order. Count that metadata
and restoration work; do not assume the receiver knows a new arrangement.

## References

1. Korn et al. (2002). [RFC 3284: VCDIFF](https://www.rfc-editor.org/rfc/rfc3284.html), Sections 1 and 3.
2. W3C (1996). [PNG Specification, Version 1.0](https://www.w3.org/TR/REC-png-961001), Sections 2.5 and 6 on reversible filtering before compression.
