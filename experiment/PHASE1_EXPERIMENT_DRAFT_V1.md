# ReferenceDelta — Phase 1 Experiment Draft v1

Updated: 2026-11-04. The environment, implementation, and 110-batch raw-difference pilot are complete. Size/Hamming-cost analysis is recorded in notebook 02; time, memory, and delivery-cost analysis remains. Phase 1 is still in progress.

**Research question:** for the same input, segmentation, and difference-encoding format, how does reference choice affect complete file size while preserving exact recovery?

**Current run:** build and verify the raw-difference representation, compare Hamming costs and execution costs, and check the predicted archive lengths. This establishes the reusable implementation; reference-dependent file-size gains require a later difference representation whose length can vary.

**Mathematical basis:** use the [reference-and-difference model and majority theorem](../docs/PHASE1_MATHEMATICAL_METHOD.md). Hold B and n fixed at the pilot settings below; all selectors receive the same ordered matrix. Total difference weight is an intermediate mathematical quantity, not a compression result.

**Expected size result:** every reference archive has \(8+\lceil n/8\rceil+\lceil Bn/8\rceil\) bytes. All observed-reference candidates therefore tie; the existing earliest-candidate rule selects the first record. Best-observed and first-record output the same file. Keep the full candidate-trial procedure and count its work; the selection criterion remains complete file length.

**Agreed comparisons:** three reference encoders using the first record, the observed reference producing the shortest complete file, and the majority reference; plus raw storage and direct zlib compression of the same packed input batch. Raw storage uses binary packing, not text characters or one byte per binary element. Each method must account for any framing needed for recovery.

**Data:** the [Bernoulli-flip model](../docs/PHASE1_DATA_DEFINITION.md) covers repeated templates, a template with small random changes, and independent uniform bits. Multiple-template mixtures are deferred.

**Codec and costs:** the [encoding/decoding definition](../docs/PHASE1_CODEC_DEFINITION.md) defines paired encoders/decoders and treats each reference algorithm separately: steps, operation counts, and memory bounds. Report complete archive bytes, decoder-package bytes, and any outer packaging bytes separately. Measure encoding and decoding time separately; retain theoretical buffer bounds and specify the actual memory measurement before execution.

## Pilot configuration

| Setting | Value |
|---|---|
| Rows per batch B | 31 |
| Bits per row n | 2048 (256 bytes) |
| Flip probability p | \(p=k/20,\quad k=0,1,\ldots,10\): 0.00, 0.05, ..., 0.50 |
| Independent batches per p | 10 |
| Total independent batches | \(11\times10=110\) |

Generate the probability grid from integer k rather than repeated floating-point addition. Each batch redraws U and Z, records its seed information, and is shared by all five methods. The [run settings](PHASE1_RUN_SETTINGS.md) define the seed scheme, baselines, and timing procedure; [phase1-pilot.json](phase1-pilot.json) stores the runner configuration. These are pilot counts; confirmation counts remain to be decided. The reference archive size predicted by the format is \(8+256+7936=8200\) bytes per batch.

## Experiment workflow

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

**Comparison plots:** p on the horizontal axis and complete archive bytes on the vertical axis, with one curve for each of the five methods at fixed B and n. The three reference curves must coincide and remain constant; use this as a format check. Plot reference-method Hamming costs separately against p; best-observed and first-record also coincide because they select the same reference. The current plots summarize the 10 independent batches at each p by their mean ± sample SD, as recorded in the [run settings](PHASE1_RUN_SETTINGS.md#analysis-and-saved-results).

**Remaining Phase 1:** finish resource-cost analysis for this baseline; design and validate a content-dependent difference encoding; run new comparisons, then fresh confirmation batches under a fixed protocol; write the Phase 1 report. Keep the current run as a separate baseline. The next encoding and confirmation counts are not yet decided.
