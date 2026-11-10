# Phase 1 — Zlib-Difference Archive Format

Updated: 2026-11-10. This format applies to `first_zlib`,
`best_observed_zlib`, and `majority_zlib`. The original five methods and
[raw-difference format](PHASE1_ARCHIVE_FORMAT.md) remain unchanged.
The [experiment outline](PHASE1_EXPERIMENT_DRAFT_V1.md) identifies the
completed pilot and separate confirmation run.

## 1. Shared conventions

One archive stores one ordered binary matrix $X$ with $B$ records and
$n$ bits per record. Require $1\le B,n\le2^{32}-1$. For the selected
$n$-bit reference $r$, form $\delta_i=x_i\oplus r$ for every row.
All three methods share the same byte layout and decoder.

The caller supplies the method name to `decode(A, method)`. That name
selects the format before any bytes are read. The archive has no method,
format-version, or candidate-index field. Method choice is pre-shared,
as in the original delivery scheme; do not guess the format from content.

## 2. Layout and packing

Let $H$ be the eight-byte header and let $\Vert$ mean byte concatenation:

$$
A=H\Vert\operatorname{pack}(r)
\Vert\operatorname{zlib}\!\left(\operatorname{pack}(\delta)\right).
$$

| Part | Start byte, counting from zero | Length |
|---|---:|---|
| Header: $B$ | $0$ | Four-byte unsigned integer, big-endian |
| Header: $n$ | $4$ | Four-byte unsigned integer, big-endian |
| Reference | $8$ | $\lceil n/8\rceil$ bytes |
| Compressed differences | $8+\lceil n/8\rceil$ | One complete zlib stream through the end of the archive |

Pack the reference separately. Concatenate difference rows in their
original order, then pack the resulting $Bn$ bits once. Place the first
bit in the most significant position of each byte. Append zero bits only
to the end of each packed sequence; there is no padding between rows.
The packed difference payload before compression has $\lceil Bn/8\rceil$
bytes. The reference is not compressed.

## 3. Compression and complete length

The compressed differences use the zlib wrapper [1] around DEFLATE data
[2]. The eight-byte matrix header, packed reference, and XOR preprocessing
are defined by this project.

Use zlib level 6, wbits 15, the default strategy, and no preset dictionary.
Start and finish one new stream for each candidate archive. Retain any
size increase; there is no automatic raw fallback or outer recompression.
The zlib stream's own header and trailer are part of the archive.

$$
\lvert A\rvert_{\mathrm{bytes}}
=8+\left\lceil\frac n8\right\rceil
+\left\lvert\operatorname{zlib}\!\left(\operatorname{pack}(\delta)\right)
\right\rvert_{\mathrm{bytes}}.
$$

For the same input, header and reference lengths are fixed. Reference
contents and compressed difference length may change with the candidate.
`best_observed_zlib` minimizes this complete length. Equal lengths retain
the earlier candidate, and every candidate trial counts toward encoding
cost. `first_zlib` uses the first record. `majority_zlib` chooses the
majority bit in each column and zero when the zero and one counts are equal.
This rule minimizes total Hamming distance to the reference.

## 4. Decoding and archive validation

1. Read the eight-byte header and require positive $B,n$.
2. Read exactly $\lceil n/8\rceil$ reference bytes. Require any unused
   trailing reference bits to be zero.
3. Decompress the remaining bytes as one zlib stream with wbits 15.
   Require a complete valid stream, with no trailing bytes or extra streams.
4. Require exactly $\lceil Bn/8\rceil$ decompressed bytes. Reject both
   shorter and longer payloads, and require unused trailing bits to be zero.
5. Keep the first $n$ reference bits and $Bn$ difference bits. Reshape
   the differences into the original $B$ rows, then recover
   $x_i=r\oplus\delta_i$ in order.

Reject truncated headers or references, zero dimensions, malformed or
incomplete streams, trailing stream data, wrong decompressed lengths,
and nonzero padding. The decoder needs the archive and shared conventions;
it does not use the original $X$ or generator state.

## 5. API and delivery accounting

Use `encode(X, method)` and `decode(A, method)` with an explicit added
method name. `extract_reference(A, method="first")` preserves the original
default; use `method="first_zlib"`, `"best_observed_zlib"`, or
`"majority_zlib"` when inspecting a zlib-difference archive.

Decoder package $P$ contains complete copies of
`reference_delta/__init__.py` and `reference_delta/codecs.py`.
Python, NumPy, the standard library, and method choice are pre-shared.
Measure the actual file lengths and hashes for each implementation used;
the historical package byte count does not apply automatically.

With no outer packaging, single-archive delivery counts
$\lvert P\rvert_{\mathrm{bytes}}+\lvert A\rvert_{\mathrm{bytes}}$.
For $m$ archives using one shared package, charge $\lvert P\rvert_{\mathrm{bytes}}$
once and add the $m$ archive lengths. Runtime memory and execution time
are separate measurements; compression and decompression workspace are
not excluded merely because they belong to zlib.

## 6. Experiment scope

[phase1-zlib-differences.json](phase1-zlib-differences.json) selects all
eight methods for stage 1, with $B=31$, $n=2048$, eleven $p$ values,
ten batches per $p$, and five timing repetitions. Every method receives
the same ordered input within a batch. Keep the original stage 0 pilot
and notebook 02 analysis as a separate baseline.

[Notebook 03](../notebooks/03_phase1_delta_codec.ipynb) retains the design
and small examples using the reusable module, followed by the completed
stage 1 analysis. [Notebook 04](../notebooks/04_phase1_confirmation.ipynb)
records the fresh confirmation batches generated under a fixed protocol
and implementation, and the Phase 1 summary.

## References

1. Deutsch and Gailly (1996). [RFC 1950: ZLIB Compressed Data Format](https://www.rfc-editor.org/rfc/rfc1950.html), Section 2.
2. Deutsch (1996). [RFC 1951: DEFLATE Compressed Data Format](https://www.rfc-editor.org/rfc/rfc1951.html), Section 3.
