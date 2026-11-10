# Phase 1 — Mathematical Method

Updated: 2026-11-10. Status: mathematical basis; numerical experiment settings and the concrete file format are recorded in experiment/.

## 1. Input and controlled variables

\[
X=\underbrace{\begin{pmatrix}
x_{11}&x_{12}&\cdots&x_{1n}\\
x_{21}&x_{22}&\cdots&x_{2n}\\
\vdots&\vdots&\ddots&\vdots\\
x_{B1}&x_{B2}&\cdots&x_{Bn}
\end{pmatrix}}_{B\text{ rows}\ \times\ n\text{ columns}}
\in\mathbb F_2^{B\times n},
\qquad x_i=(x_{i1},\ldots,x_{in}).
\]

\[
\underbrace{i=1,\ldots,B}_{\text{row / record index}},
\qquad
\underbrace{j=1,\ldots,n}_{\text{column / bit-position index}}.
\]

Thus \(x_i\) is row i (n bits), while \(x_{ij}\) is one bit in row i, column j. References and differences are also n-bit row vectors.

\[
B,n\in\mathbb Z^{+},\qquad B\text{ fixed},\qquad
s=x_1\Vert\cdots\Vert x_B,\quad |s|=Bn.
\]

Here \(\Vert\) denotes concatenation. Within each comparison: **X fixed, r varies** — identical segmentation, bit order, and record order. Tails and padding are deferred to the format.

## 2. Reference, difference, and reconstruction

Encoding data relative to a reference is an established compression approach;
RFC 3284 describes it through the VCDIFF format [1]. This project defines
fixed-position XOR differences and its own archive layout. The equations
below specify that model.

\[
r\in\mathbb F_2^n,\qquad \delta_i=x_i\oplus r,
\qquad
\boxed{r\oplus\delta_i=r\oplus(x_i\oplus r)=x_i.}
\]

The reference need not be an observed record. Recovery requires r and every ordered difference. These are storage definitions: no code-space membership or error-weight bound is assumed.

## 3. Mathematical objective

\[
\boxed{J_X(r)=\sum_{i=1}^{B}\operatorname{wt}(x_i\oplus r)
=\sum_{i=1}^{B}d_H(x_i,r).}
\]

Each summand counts mismatches across one row's n positions; J sums over all B rows. Counts use ordinary integers. J is neither matrix rank nor encoded file length.

## 4. Majority rule and its optimality

Fix column j and sum down its B rows. The column contains \(a_j\) ones and \(B-a_j\) zeros; reference bit \(r_j\) is compared with these B entries:

\[
a_j=\sum_{i=1}^{B}x_{ij},\qquad
\ell_j(b)=\sum_{i=1}^{B}\mathbf1\{x_{ij}\ne b\}
=\begin{cases}
a_j,&b=0,\\
B-a_j,&b=1.
\end{cases}
\]

Counts use ordinary integers, not arithmetic modulo two; \(\mathbf1\) is the mismatch indicator.

\[
J_X(r)=\sum_{i=1}^{B}\sum_{j=1}^{n}\mathbf1\{x_{ij}\ne r_j\}
=\sum_{j=1}^{n}\ell_j(r_j).
\]

Each bit minimizes its column independently. Choose zero when the zero and one counts are equal:

\[
r_j^*:=r_j^{\mathrm{maj}}=
\begin{cases}
1,&a_j>B/2,\\
0,&a_j\le B/2.
\end{cases}
\qquad\Longrightarrow\qquad
\boxed{J_X(r^*)=\min_{r\in\mathbb F_2^n}J_X(r)
=\sum_{j=1}^{n}\min(a_j,B-a_j).}
\]

The minimization allows all binary references; r* need not be a row of the input.

## 5. Exact difference from the majority cost

Define the additional column cost \(\Delta_j:=\ell_j(r_j)-\ell_j(r_j^*)\).

\[
r_j=r_j^*\ \Longrightarrow\ \Delta_j=0.
\]

For \(r_j\ne r_j^*\),

\[
\Delta_j=\begin{cases}
(B-a_j)-a_j=B-2a_j,&a_j<B/2,\\
a_j-(B-a_j)=2a_j-B,&a_j>B/2,\\
B/2-B/2=0,&a_j=B/2
\end{cases}
=|B-2a_j|.
\]

Therefore, for every X and r,

\[
\boxed{
J_X(r)-J_X(r^*)
=\sum_{j=1}^{n}\Delta_j
=\sum_{j:r_j\ne r_j^*}|B-2a_j|.
}
\]

\(|B-2a_j|=|(B-a_j)-a_j|\): the zero/one count imbalance. It measures **extra** mismatches; the original majority cost is \(\min(a_j,B-a_j)\).

## 6. Equality and uniqueness

Let \(T:=\{j:2a_j=B\}\) be the tied columns. Nonnegative terms give

\[
\begin{aligned}
J_X(r)=J_X(r^*)
&\iff\sum_{j:r_j\ne r_j^*}|B-2a_j|=0\\
&\iff r_j=r_j^*\quad\text{for every }j\notin T.
\end{aligned}
\]

The notation \(\#S=|S|\) counts the elements of a set S.

For a minimizing reference, each non-tied column has only one allowed bit, which is its majority bit. Each tied column allows either 0 or 1, both with column cost B/2. Choices in different columns impose no constraints on one another. Multiplying the numbers of choices gives

\[
\boxed{
\#\left(\operatorname*{arg\,min}_{r\in\mathbb F_2^n}J_X(r)\right)
=\underbrace{1^{n-|T|}}_{\text{non-tied columns}}
\underbrace{2^{|T|}}_{\text{tied columns}}
=2^{|T|}.}
\]

This is a count derived from the equality condition above. If B is odd, a column cannot contain equal numbers of zeros and ones:

\[
B\text{ odd}\ \Longrightarrow\ T=\varnothing
\ \Longrightarrow\ |T|=0
\ \Longrightarrow\ 2^{|T|}=2^0=1.
\]

Thus r* is the unique reference minimizing J. This is uniqueness for Hamming cost, not for archive length.

For an example with both tied and non-tied columns,

\[
X=\begin{pmatrix}
0&0&0\\
0&0&1\\
0&1&0\\
1&1&1
\end{pmatrix},\qquad
(a_1,a_2,a_3)=(1,2,2),\qquad T=\{2,3\}.
\]

The first reference bit must be 0; each of the other two bits is free. Writing references as three-bit strings,

\[
\operatorname*{arg\,min}_{r\in\mathbb F_2^3}J_X(r)
=\{000,001,010,011\},\qquad
\min_{r\in\mathbb F_2^3}J_X(r)=5.
\]

\[
\#\left(\operatorname*{arg\,min}_{r\in\mathbb F_2^3}J_X(r)\right)
=1\times2\times2=4=2^{|T|}.
\]

## 7. Observed references and compression claims

Let \(R_{\mathrm{obs}}:=\{x_1,\ldots,x_B\}\). Then

\[
\boxed{J_X(r^*)\le\min_{r\in R_{\mathrm{obs}}}J_X(r)\le J_X(x_1).}
\]

For an observed row \(x_i\), equality in §6 fails exactly when a non-tied bit differs. Such a mismatch contributes a positive term to the gap:

\[
\begin{aligned}
J_X(x_i)-J_X(r^*)&=\sum_{j:x_{ij}\ne r_j^*}|B-2a_j|\ge0,\\
J_X(x_i)>J_X(r^*)&\iff\exists j\notin T:\ x_{ij}\ne r_j^*.
\end{aligned}
\]

The minimum observed cost is strictly larger when every observed row has this positive gap:

\[
J_X(r^*)<\min_{r\in R_{\mathrm{obs}}}J_X(r)
\iff
\forall i\ \exists j\notin T:\ x_{ij}\ne r_j^*.
\]

In particular, for odd B,

\[
\boxed{
J_X(r^*)<\min_{r\in R_{\mathrm{obs}}}J_X(r)
\iff r^*\notin R_{\mathrm{obs}}.
}
\]

An example (not an experiment-size choice):

\[
X=\begin{pmatrix}1&0&0\\0&1&0\\0&0&1\end{pmatrix}
\ \Longrightarrow\ r^*=(0,0,0),\quad
J_X(r^*)=3,\quad J_X(x_1)=J_X(x_2)=J_X(x_3)=4.
\]

These are Hamming-cost guarantees, not evidence of a recovered hidden center or a shorter file. Under one common coding method, let \(L(X;r)\) be the complete serialized length, including reference, differences, framing, and decoding metadata:

\[
\boxed{J_X(r_1)<J_X(r_2)\ \not\Rightarrow\ L(X;r_1)<L(X;r_2).}
\]

Best observed reference by J and best observed reference by L are different selection criteria. The Phase 1 codec comparison uses the latter; the minimum over J above remains a mathematical benchmark. \(L(X;r)\) describes an internal candidate cost, not an additional input to the complete encoder E(X).

Decoder delivery costs, operation counts, and running-memory bounds are defined in the [codec definition](PHASE1_CODEC_DEFINITION.md).

## 8. Use in Phase 1

Fixed-B reference comparison → common lossless format → exact-recovery checks and complete-size measurements.

The [data definition](PHASE1_DATA_DEFINITION.md) specifies the generation model. Pilot settings, comparison methods, raw-difference archive layout, and remaining decisions are tracked in the [Phase 1 outline](../experiment/PHASE1_EXPERIMENT_DRAFT_V1.md).

## References

1. Korn et al. (2002). [RFC 3284: The VCDIFF Generic Differencing and Compression Data Format](https://www.rfc-editor.org/rfc/rfc3284.html), Sections 1 and 3.
