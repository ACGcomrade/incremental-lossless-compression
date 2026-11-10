# Phase 1 — Encoding, Decoding, and Cost Definition

Updated: 2026-11-10. Scope: fixed B and n, matching encoder/decoder, no transmission noise, and no outer recompression. Concrete byte representations and experiment procedures are recorded in experiment/.

VCDIFF [1] is a standard format for encoding data relative to a reference.
The algorithms below define this project's
fixed-position XOR representation, reference rules, and cost accounting.

## 1. Paired encoder and decoder

**Definition.** For an ordered input matrix

\[
X=\begin{pmatrix}x_1\\\vdots\\x_B\end{pmatrix}
\in\mathbb F_2^{B\times n},
\]

E is a complete encoding algorithm and D is its matching decoding algorithm:

\[
\boxed{A=E(X),\qquad D(E(X))=X.}
\]

A is the encoded file, a byte sequence. E receives only X; all choices and intermediate variables belong inside the algorithm. The definition does not require a reference. In Sections 4–6, E and D refer to the particular algorithm described in that section.

**Lemma — Injectivity.**

\[
E(X)=E(Y)
\quad\Longrightarrow\quad
D(E(X))=D(E(Y))
\quad\Longrightarrow\quad X=Y.
\]

## 2. Operation counts and memory

Inside \(T(\cdot)\) and \(M(\cdot)\), E(X) or D(A) denotes executing that algorithm on its input. T counts the execution's operations; M measures its peak running-data memory. These quantities describe the execution, rather than the returned file or matrix alone.

**Definition — T counts elementary operations.**

\[
T(E(X)):=\text{operations executed by the complete encoder on X},
\]

\[
T(D(A)):=\text{operations executed by the complete decoder on A}.
\]

Reference selection, when used, is included in \(T(E(X))\). One bit read/write or XOR, and one machine-word addition/comparison, each cost \(O(1)\). Let w be the machine-word width in bits; counters and indices fit in a word. Bounds retain B and n even though B is fixed experimentally.

**Definition — M counts peak running-data memory, in bits.** \(M(E(X))\) and \(M(D(A))\) include resident input, output, and temporary buffers. They exclude the fixed program/runtime itself. This memory is different from the decoder's file size \(|P|_{\mathrm{bytes}}\).

The memory calculations use the following concrete assumptions:

1. Store matrix entries as consecutive bits: a B-by-n binary matrix occupies Bn bits in this model.
2. Keep the input in memory during the call. The encoder additionally stores a complete difference matrix; the decoder stores the recovered differences and constructs a separate output matrix.
3. Count temporary buffers needed by the byte representation separately. Their sizes depend on its implementation.

**Why an \(O(w)\) term appears.** A machine word holds w bits. For example, keeping a row index i and a column index j uses

\[
\underbrace{w+w}_{i\text{ and }j}=2w=O(w)\text{ bits}.
\]

The loops update and reuse these variables; Bn iterations do not store Bn copies of them. A fixed number of indices, lengths, and similar scalar variables therefore uses \(O(w)\) bits, or \(O(1)\) machine words. The majority method's n column counters are an array and are counted separately as nw bits.

These calculations describe the stated storage model. The pilot separately records input payload plus peak newly traced allocations. This is a partial implementation-memory estimate, not exact M or process RSS; its scope is specified in the [run settings](../experiment/PHASE1_RUN_SETTINGS.md#memory-and-decoder-delivery).

## 3. File and delivery sizes

Let $P$ be the decoder package delivered to the receiver, including required nonshared files. The common preinstalled runtime is excluded from delivery size; the pilot's decoder files and shared runtime are specified in the [run settings](../experiment/PHASE1_RUN_SETTINGS.md#memory-and-decoder-delivery). For one archive $A$ and one copy of $P$:

\[
\boxed{\text{total delivery bytes}
=|P|_{\mathrm{bytes}}+|A|_{\mathrm{bytes}}+\varepsilon.}
\]

\(|P|_{\mathrm{bytes}}\) sums the delivered decoder file lengths. With no outer wrapper, \(\varepsilon=0\). Otherwise, with no outer recompression,

\[
\varepsilon=|\text{delivered bundle}|_{\mathrm{bytes}}
-|A|_{\mathrm{bytes}}-|P|_{\mathrm{bytes}}.
\]

Only outer headers, file-directory entries, manifests, and alignment padding belong to \(\varepsilon\). Headers inside A are already in \(|A|_{\mathrm{bytes}}\). Same inner encoding does not guarantee equal outer padding; ordinary folders add no file-content bytes under this logical-byte measurement.

For $m$ archives $A_0,\ldots,A_{m-1}$ sharing one delivered copy of $P$, with no outer wrapper ($\varepsilon=0$), define their combined delivery cost as

$$
C_{\mathrm{shared}}
=\underbrace{\lvert P\rvert_{\mathrm{bytes}}}_{\text{one copy of }P}
+\sum_{t=0}^{m-1}\lvert A_t\rvert_{\mathrm{bytes}}.
$$

The package contribution per archive is $\lvert P\rvert_{\mathrm{bytes}}/m$; this is an allocation of the one fixed package cost, not the full average delivery cost. Summing $m$ single-archive delivery costs instead charges $m$ copies of $P$.

## 4. Algorithm 1 — First-record reference

**Encode.** All steps occur inside E(X).

1. Copy the first record: \(r=x_1\).
2. Form the ordered differences:

   \[
   \delta=\begin{pmatrix}
   x_1\oplus r\\\vdots\\x_B\oplus r
   \end{pmatrix}\in\mathbb F_2^{B\times n}.
   \]

3. Write r and the encoded differences into the complete file A; return A.

**Decode.** D(A) reads the stored reference and differences, then returns

\[
D(A)=\begin{pmatrix}
r\oplus\delta_1\\\vdots\\r\oplus\delta_B
\end{pmatrix}
=\begin{pmatrix}x_1\\\vdots\\x_B\end{pmatrix}=X.
\]

The chosen byte representation must recover the stored r and differences exactly.

**Encoding operation count.** Follow the encoder's steps:

1. Read the first row from left to right and copy its n bits into r.
2. For each row i, visit positions \(j=1,\ldots,n\). Read \(x_{ij}\) and \(r_j\), compute their XOR, and store \(\delta_{ij}\). The row calculation is

   \[
   \delta_i=(x_{i1}\oplus r_1,\ldots,x_{in}\oplus r_n).
   \]

   One row needs n XORs. Repeating over all B rows gives

   \[
   \underbrace{n+\cdots+n}_{B\text{ rows}}=Bn\text{ XORs}.
   \]

3. Encode r and the differences into file bytes. This last step's operation count depends on the chosen byte representation and its implementation.

Each visited position also takes a constant number of reads, writes, and loop operations. Adding these three stages gives

\[
\begin{aligned}
T(E(X))
&=\underbrace{O(n)}_{\text{choose/copy first record}}
+\underbrace{B\,n\,O(1)}_{\text{construct differences}}
+\text{byte-encoding operations}\\
&=O(Bn)+\text{byte-encoding operations}.
\end{aligned}
\]

**Decoding operation count.** First read r and the differences from A. Next visit each difference row, computing and writing

\[
x_i=(r_1\oplus\delta_{i1},\ldots,r_n\oplus\delta_{in}).
\]

There are n output positions per row and B rows. Reading the encoded representation and reconstructing these Bn positions gives

\[
\begin{aligned}
T(D(A))
&=\text{byte-decoding operations}
+\underbrace{B\,n\,O(1)}_{\text{reconstruct output}}\\
&=\text{byte-decoding operations}+O(Bn).
\end{aligned}
\]

**Memory.** The encoder retains input X (Bn bits), r (n bits), differences (Bn bits), and output A (\(8|A|_{\mathrm{bytes}}\) bits):

\[
M(E(X))\le 2Bn+n+8|A|_{\mathrm{bytes}}
+\text{extra byte-encoding workspace}+O(w).
\]

The decoder retains input A, recovered r and differences, and a separate Bn-bit output:

\[
M(D(A))\le 8|A|_{\mathrm{bytes}}+n+2Bn
+\text{extra byte-decoding workspace}+O(w).
\]

Thus the explicitly listed buffers use \(O(Bn+8|A|_{\mathrm{bytes}}+w)\) bits in each direction; additional byte-coding workspace is still to be derived.

## 5. Algorithm 2 — Best observed reference by file length

The criterion is the length of the complete candidate file, including its reference and format fields. All candidate trials are internal steps of one call E(X).

**Encode — one candidate.** Fix \(i\in\{1,\ldots,B\}\) and copy \(r=x_i\). The difference matrix for this trial is

\[
\delta=
\underbrace{\begin{pmatrix}
x_{11}\oplus x_{i1}&x_{12}\oplus x_{i2}&\cdots&x_{1n}\oplus x_{in}\\
x_{21}\oplus x_{i1}&x_{22}\oplus x_{i2}&\cdots&x_{2n}\oplus x_{in}\\
\vdots&\vdots&\ddots&\vdots\\
x_{B1}\oplus x_{i1}&x_{B2}\oplus x_{i2}&\cdots&x_{Bn}\oplus x_{in}
\end{pmatrix}}_{B\text{ input rows}\ \times\ n\text{ bit positions}}.
\]

The candidate i stays fixed while every input row is processed. Each of the B rows requires n XORs:

\[
\text{XORs for candidate }i
=\underbrace{n+\cdots+n}_{B\text{ rows}}=Bn.
\]

Write this reference and these differences into a trial file \(A_i\).

**Encode — all candidates.** Repeat for \(i=1,\ldots,B\). Keep the shortest file seen so far; retain the earlier candidate on equal length. Release each losing file and reuse the difference buffer. Return the retained file A.

\[
|A|_{\mathrm{bytes}}=\min_{1\le i\le B}|A_i|_{\mathrm{bytes}}.
\]

The winning file is already encoded; there is no additional final encoding.

**Decode.** D(A) reads the winning reference and its differences once, then returns

\[
D(A)=\begin{pmatrix}
r\oplus\delta_1\\\vdots\\r\oplus\delta_B
\end{pmatrix}=X.
\]

Reference search belongs entirely to E.

**Encoding operation count.** For each candidate i, perform the same sequence:

1. Copy the n bits of \(x_i\) into r.
2. Construct the complete difference matrix displayed above, using Bn XORs.
3. Write the trial file \(A_i\), then compare its length with the best file retained so far.

Repeating the copies for B candidates visits Bn reference bits. Repeating the difference construction gives

\[
\text{total XORs}
=\underbrace{Bn+\cdots+Bn}_{B\text{ candidates}}=B^2n.
\]

Each trial has its own byte-encoding cost. The first file initializes the retained minimum; each of the remaining B-1 files needs one length comparison. Summing these groups gives

\[
\begin{aligned}
T(E(X))
&=\underbrace{B\,O(n)}_{\text{candidate references}}
+\underbrace{B\,O(Bn)}_{\text{trial differences}}
+\sum_{i=1}^{B}\underbrace{\text{operations to write }A_i}_{\text{trial byte encoding}}
+\underbrace{O(B)}_{\text{select shortest file}}\\
&=O(B^2n)+\sum_{i=1}^{B}\text{operations to write }A_i.
\end{aligned}
\]

These bounds describe sequential full trials; the byte-encoding costs need not be equal across candidates.

**Decoding operation count.** Read only the retained file A, recovering its reference and differences. For each row, visit its n positions, compute \(r_j\oplus\delta_{ij}\), and write the recovered bit. There are Bn output positions; the rejected candidate files contribute no decoder work. Therefore

\[
\begin{aligned}
T(D(A))
&=\text{byte-decoding operations}
+\underbrace{Bn\,O(1)}_{\text{reconstruct one matrix}}\\
&=\text{byte-decoding operations}+O(Bn).
\end{aligned}
\]

**Memory.** Keep one input matrix, one reusable difference matrix, one reference, and at most two trial files: the current file and the best file. Temporary storage is not multiplied by B.

\[
\begin{aligned}
M(E(X))\le{}&2Bn+n
+\underbrace{16\max_{1\le i\le B}|A_i|_{\mathrm{bytes}}}_{2\text{ files}\ \times\ 8\text{ bits per byte}}\\
&+\text{largest extra trial workspace}+O(w).
\end{aligned}
\]

The listed encoder buffers use \(O(Bn+8\max_i|A_i|_{\mathrm{bytes}}+w)\) bits. The bound uses the largest trial file, which may exceed the retained file A.

During decoding, retain only A, its recovered reference and differences, and the separate reconstructed output:

\[
M(D(A))\le 8|A|_{\mathrm{bytes}}+n+2Bn
+\text{extra byte-decoding workspace}+O(w).
\]

The listed decoder buffers use \(O(Bn+8|A|_{\mathrm{bytes}}+w)\) bits; rejected trial files are not decoder inputs.

## 6. Algorithm 3 — Majority reference

**Encode.** All steps occur inside E(X).

1. Count the ones in each column:

   \[
   a_j=\sum_{i=1}^{B}x_{ij},\qquad j=1,\ldots,n.
   \]

2. Construct the reference, choosing zero on ties:

   \[
   r_j=\begin{cases}
   1,&a_j>B/2,\\
   0,&a_j\le B/2.
   \end{cases}
   \]

3. Release the column-count array. Construct \(\delta_i=x_i\oplus r\) for all B rows.
4. Write r and the encoded differences into A; return A.

**Decode.** D(A) reads the stored majority reference and differences, then returns

\[
D(A)=\begin{pmatrix}
r\oplus\delta_1\\\vdots\\r\oplus\delta_B
\end{pmatrix}=X.
\]

The decoder uses the stored reference; it does not recompute the column counts.

**Encoding operation count.** Follow the encoder's four steps:

1. Fix a column j. Initialize its counter to zero, read the B entries, and add each bit to the counter using ordinary integer arithmetic:

   \[
   a_j=\underbrace{x_{1j}+x_{2j}+\cdots+x_{Bj}}_{B\text{ input bits}},
   \qquad j=1,\ldots,n.
   \]

   Repeating for n columns visits \(B+\cdots+B=Bn\) input positions and performs a constant amount of work per position.
2. Compare each \(a_j\) with \(B/2\) and write \(r_j\). There are n comparisons and n reference bits.
3. After releasing the counters, visit every row i and position j again. Compute and store \(\delta_{ij}=x_{ij}\oplus r_j\): n XORs per row, Bn in total.
4. Write the reference and differences as file bytes.

These steps correspond, in order, to the four terms below:

\[
\begin{aligned}
T(E(X))
&=\underbrace{Bn\,O(1)}_{\text{count input bits}}
+\underbrace{n\,O(1)}_{\text{choose reference bits}}
+\underbrace{Bn\,O(1)}_{\text{construct differences}}
+\text{byte-encoding operations}\\
&=O(Bn)+\text{byte-encoding operations}.
\end{aligned}
\]

**Decoding operation count.** First read the stored r and differences. For each row i, compute \(r_j\oplus\delta_{ij}\) at each of its n positions and store the recovered bit. Repeating for B rows requires Bn XORs. Column counting and majority decisions were completed by the encoder, so the decoder's work is

\[
\begin{aligned}
T(D(A))
&=\text{byte-decoding operations}
+\underbrace{Bn\,O(1)}_{\text{reconstruct output}}\\
&=\text{byte-decoding operations}+O(Bn).
\end{aligned}
\]

**Memory.** Each column count represents an integer from 0 to B and occupies one w-bit machine word. The count array uses nw bits. It is released before constructing the full difference matrix.

\[
\begin{array}{ll}
\text{Count/reference stage:}&Bn+nw+n\text{ bits},\\
\text{File-encoding stage:}&2Bn+n+8|A|_{\mathrm{bytes}}
+\text{extra byte-encoding workspace}.
\end{array}
\]

\(M(E(X))\) is bounded by the larger of these two stage bounds, plus \(O(w)\) bookkeeping bits. The listed buffers therefore use \(O(Bn+nw+8|A|_{\mathrm{bytes}}+w)\) bits; the stage bounds show which buffers coexist.

During decoding, retain A, its reference and differences, and a separate reconstructed output. No column-count buffer is needed:

\[
M(D(A))\le 8|A|_{\mathrm{bytes}}+n+2Bn
+\text{extra byte-decoding workspace}+O(w).
\]

The listed decoder buffers use \(O(Bn+8|A|_{\mathrm{bytes}}+w)\) bits; no column-count array is required.

## 7. Byte-representation costs

The byte-encoding/decoding terms account for the selected representation and its temporary workspace. Raw packing is a valid lossless representation; an additional compressor is not required by the paired-codec definition. Concrete implementation costs belong with the [archive format](../experiment/PHASE1_ARCHIVE_FORMAT.md) and [experiment workflow](../experiment/PHASE1_EXPERIMENT_DRAFT_V1.md).

### 7.1 Zlib-compressed differences

The added methods `first_zlib`, `best_observed_zlib`, and `majority_zlib`
use the reference rules in Sections 4–6. They share one byte representation:
pack the complete difference matrix in row order, then compress it as one
zlib stream. The stream uses the zlib wrapper [2] and DEFLATE compressed
data [3]. Store the project header and packed reference explicitly.

\[
A=H\Vert\operatorname{pack}(r)
\Vert\operatorname{zlib}\!\left(\operatorname{pack}(\delta)\right).
\]

The [zlib-difference format](../experiment/PHASE1_ZLIB_DIFFERENCE_FORMAT.md)
defines the boundaries, compression settings, and strict recovery checks.
The original `first`, `best_observed`, and `majority` methods retain their
raw-difference format; `raw` and direct-input `zlib` also remain available.

For a fixed input, the header and reference lengths are fixed. The reference
contents and compressed difference length can change with the candidate.
`best_observed_zlib` minimizes the complete archive length, including the
zlib header and trailer. Equal lengths retain the earlier candidate.
Every candidate's compression belongs to encoding time. Majority still
minimizes Hamming cost $J$; it need not minimize complete archive length.

The three added methods use a common decoder. It reads the stored reference,
decompresses the differences, and reconstructs the input. Compression and
decompression belong to the byte-encoding and byte-decoding cost terms;
their workspace also contributes to memory use. The earlier symbolic
bounds retain these workspace terms rather than treating zlib as free.

The public calls are `encode(X, method)`, `decode(A, method)`, and
`extract_reference(A, method="first")`. Pass the added method name when
reading a zlib-difference archive. The method is pre-shared; no method or
format tag is added to the eight-byte header.

Notebook 03 records the design, small examples, and completed eight-method
pilot analysis. Notebook 04 records the separate confirmation run and
Phase 1 summary. The [experiment outline](../experiment/PHASE1_EXPERIMENT_DRAFT_V1.md)
identifies the saved runs.

Decoder package $P$ still consists of the complete `__init__.py` and
`codecs.py` files. Count their actual bytes and hashes for the implementation
used in each run. The historical package size is not a fixed cost for this
new implementation.

## References

1. Korn et al. (2002). [RFC 3284: VCDIFF](https://www.rfc-editor.org/rfc/rfc3284.html), Sections 1 and 3.
2. Deutsch and Gailly (1996). [RFC 1950: ZLIB Compressed Data Format](https://www.rfc-editor.org/rfc/rfc1950.html), Section 2.
3. Deutsch (1996). [RFC 1951: DEFLATE Compressed Data Format](https://www.rfc-editor.org/rfc/rfc1951.html), Section 3.
