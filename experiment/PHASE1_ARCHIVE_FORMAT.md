# Phase 1 — Archive Format

Updated: 2026-11-10. Difference content is stored as raw packed bits.

This project defines the fixed-position XOR layout below. VCDIFF [1]
provides delta-compression background with a different instruction-based
layout.

The three reference methods store one batch per file, with one common matching decoder. Each complete encoder returns A. The archive structure is

\[
\boxed{A=\text{header}\Vert\text{reference}\Vert\text{difference content}.}
\]

Here \(\Vert\) is byte concatenation. Reference stores the packed bits of r; difference content stores the packed bits of the complete difference matrix \(\delta\). Both are stored directly, without an additional compression step.

**Header and boundaries.** Store B and n so the decoder obtains the matrix dimensions from A. Each field is a four-byte unsigned integer, most significant byte first (big-endian), with no padding between fields. This draft supports \(1\le B,n\le2^{32}-1\); it does not choose their experiment values.

| File part | Start byte, counting from zero | Length | Meaning |
|---|---:|---:|---|
| Header: B | 0 | 4 bytes | Number of rows |
| Header: n | 4 | 4 bytes | Bits per row |
| Reference | 8 | \(\lceil n/8\rceil\) bytes | Packed r |
| Difference content | \(8+\lceil n/8\rceil\) | \(\lceil Bn/8\rceil\) bytes | Raw packed differences |

Fixed-width header fields give a known reference start. The value n gives the reference end; B and n determine the length of the difference content, which ends at the end of the file. Since r is stored explicitly, decoding does not require the reference-selection rule or candidate index.

**Packing.** Within each byte, place the first bit in the most significant position. Pack r separately. Concatenate the difference rows in their original order, then pack that entire sequence once:

\[
\underbrace{(r_1,\ldots,r_n)}_{n\text{ bits}},
\qquad
\underbrace{(\delta_{11},\ldots,\delta_{1n},\delta_{21},\ldots,\delta_{Bn})}_{Bn\text{ bits}}.
\]

Append zero bits only to the end of each sequence until its length is a multiple of eight. Thus

\[
\begin{aligned}
\text{packed reference bytes}&=\left\lceil\frac n8\right\rceil,\\
\text{difference content bytes}&=\left\lceil\frac{Bn}8\right\rceil.
\end{aligned}
\]

There is no padding between difference rows. The decoder knows the meaningful lengths n and Bn from the header. The bounded padding per buffer is included in the constant-size terms of the memory bounds.

For example, B=3 and n=5 give a one-byte reference and two bytes of packed differences. With \(r=10110\) and \(\delta_1=00000,\delta_2=00001,\delta_3=10000\), the packed sequences are

\[
\begin{aligned}
r:&\quad10110\,\underbrace{000}_{\text{padding}},\\
\delta:&\quad00000000\;0110000\underbrace{0}_{\text{padding}}.
\end{aligned}
\]

Those two difference bytes are stored directly. This example occupies \(8+1+2=11\) archive bytes.

**Decoding the file.** These steps complete the byte-level outline of D(A):

1. Read the first eight bytes to obtain B and n.
2. Read the next \(\lceil n/8\rceil\) bytes; unpack and keep the first n bits as r.
3. Read the remaining \(\lceil Bn/8\rceil\) bytes as the packed differences.
4. Unpack, keep the first Bn bits, and split them into B consecutive rows of n bits.
5. Return the rows \(x_i=r\oplus\delta_i\), preserving their order.

**Complete archive size.** Adding the three file parts gives

\[
\boxed{|A|_{\mathrm{bytes}}=8+\left\lceil\frac n8\right\rceil
+\left\lceil\frac{Bn}8\right\rceil.}
\]

This counts the full header and both packed fields, including their padding. At fixed B and n the three reference methods always produce the same archive length, regardless of X, r, or p. Decoder-package and outer-packaging costs follow the [codec cost definition](../docs/PHASE1_CODEC_DEFINITION.md#3-file-and-delivery-sizes).

## Baseline layouts

Both baselines use the same eight-byte B,n header and packing rules. Each has its matching decoder.

| Method | Content after the header | Recovery |
|---|---|---|
| Raw | Entire packed X | Unpack the first Bn bits and reshape |
| Direct zlib | One zlib stream containing the entire packed X | Decompress, then unpack the first Bn bits and reshape |

The raw baseline occupies \(8+\lceil Bn/8\rceil=7944\) bytes at the pilot dimensions; its matrix payload alone is 7936 bytes. Save generated inputs in this raw format. During timing, the raw encoder must produce its output rather than return cached file bytes.

The zlib stream uses the wrapper defined in RFC 1950 [2] and DEFLATE compressed data defined in RFC 1951 [3]. Its own header and trailer are counted in the complete archive length. Create one new stream per archive, retain expansion, and use no automatic raw fallback or outer recompression. Parameters and execution order are specified in the [run settings](PHASE1_RUN_SETTINGS.md).

## References

1. Korn et al. (2002). [RFC 3284: VCDIFF](https://www.rfc-editor.org/rfc/rfc3284.html), Sections 1 and 3–4.
2. Deutsch and Gailly (1996). [RFC 1950: ZLIB Compressed Data Format](https://www.rfc-editor.org/rfc/rfc1950.html), Section 2.
3. Deutsch (1996). [RFC 1951: DEFLATE Compressed Data Format](https://www.rfc-editor.org/rfc/rfc1951.html), Section 3.
