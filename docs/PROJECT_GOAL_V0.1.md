# ReferenceDelta — Project Goal v0.1

Status: Phase 1 complete; Phase 2 planned. Updated: 2026-11-10.

Investigate when choosing and updating shared references can reduce the complete storage cost of lossless data representations. Evaluate the benefits and limitations together with the cost of selecting, storing, and maintaining references.

Current phases:

1. **Offline batches:** compare reference choices on the same data and measure complete archive size, exact recovery, encoding/decoding time, memory, and delivery cost. Completed in Notebooks 01–04.
2. **Stream compression:** encode and decode records incrementally as they arrive. Investigate reference selection and updates, residual representations, and the metadata needed for exact recovery. Evaluate compressed and delivery bytes, processing time, decoding latency, and memory.

Phase 2 reference decisions use records already received. Its stream format,
update rules, baselines, and experiments will be defined next. Further work
will be planned from the Phase 2 results.
