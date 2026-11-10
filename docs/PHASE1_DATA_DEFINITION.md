# Phase 1 — Data Definition

Updated: 2026-11-10. Status: Bernoulli-flip model and three data conditions agreed; pilot settings are recorded in experiment/.

## 1. Objects and dimensions

\[
B,n\in\mathbb Z^{+},\qquad 0\le p\le\tfrac12,
\qquad B\text{ fixed}.
\]

\[
\underbrace{i=1,\ldots,B}_{\text{row / record index}},
\qquad
\underbrace{j=1,\ldots,n}_{\text{column / bit-position index}}.
\]

| Object | Shape (rows × columns) | Meaning |
|---|---|---|
| \(U=(U_1,\ldots,U_n)\) | \(1\times n\) | Shared binary template |
| \(Z=(Z_{ij})\) | \(B\times n\) | Binary flip indicators |
| \(X=(X_{ij})\) | \(B\times n\) | Generated binary records |

For the matrices X and Z, a single subscript selects a whole row; two subscripts select one bit:

\[
X_i=(X_{i1},\ldots,X_{in}),\qquad
Z_i=(Z_{i1},\ldots,Z_{in}).
\]

Uppercase symbols denote random objects; lowercase values denote one draw. The [mathematical method](PHASE1_MATHEMATICAL_METHOD.md) treats a realized batch as fixed and calls it X.

## 2. Distribution and independence

For a binary random variable V,

\[
V\sim\operatorname{Bernoulli}(q)
\quad\Longleftrightarrow\quad
\Pr(V=1)=q,\quad\Pr(V=0)=1-q.
\]

The symbol \(\sim\) specifies a distribution, not a realized value. Generate

\[
\boxed{
U_j\overset{\mathrm{iid}}{\sim}\operatorname{Bernoulli}(1/2),
\qquad
Z_{ij}\overset{\mathrm{iid}}{\sim}\operatorname{Bernoulli}(p),
\qquad U\perp Z.
}
\]

**iid = independent and identically distributed.** The template bits are mutually independent with the same distribution. All flip indicators, across rows and columns, are mutually independent with the same p. The entire template and flip matrix are also independent (\(U\perp Z\)). Same distribution does not mean identical sampled values.

## 3. Flip rule and matrix construction

\[
Z_{ij}=\begin{cases}
1,&\text{flip template bit }j\text{ in record }i,\\
0,&\text{keep template bit }j\text{ in record }i.
\end{cases}
\]

\[
X_{ij}=U_j\oplus Z_{ij}
=\begin{cases}
U_j,&Z_{ij}=0,\\
1-U_j,&Z_{ij}=1.
\end{cases}
\qquad X_i=U\oplus Z_i.
\]

For the whole batch, repeat the same row U:

\[
\boxed{
X=\underbrace{\begin{pmatrix}U\\\vdots\\U\end{pmatrix}}_{B\times n}
\oplus
\underbrace{\begin{pmatrix}Z_1\\\vdots\\Z_B\end{pmatrix}}_{B\times n}
\in\mathbb F_2^{B\times n}.
}
\]

XOR is coordinatewise addition in \(\mathbb F_2\). Given U, the generated rows are independent; without conditioning on U, they generally share dependence through the template.

## 4. Hamming weight and distance

Hamming weight maps a vector to an integer count:

\[
\operatorname{wt}:\mathbb F_2^n\longrightarrow\{0,\ldots,n\},
\qquad
\operatorname{wt}(v)=\sum_{j=1}^{n}\mathbf1\{v_j=1\}.
\]

Fix row i and sum across its n bit positions. Since \(X_i\oplus U=Z_i\),

\[
\boxed{
d_H(X_i,U)
=\operatorname{wt}(X_i\oplus U)
=\operatorname{wt}(Z_i)
=\sum_{j=1}^{n}\mathbf1\{Z_{ij}=1\}.
}
\]

Writing this as \(\sum_j Z_{ij}\) interprets 0 and 1 as ordinary integers. It is not a sum modulo two. Each flip contributes one; no extra coordinate weights are introduced.

\[
z_i=(1,0,1)
\quad\Longrightarrow\quad
\operatorname{wt}(z_i)=1+0+1=2,
\qquad 1\oplus0\oplus1=0.
\]

\[
W_i:=\underbrace{\operatorname{wt}(Z_i)}_{\text{row }i:\ n\text{ bits}}
\sim\operatorname{Binomial}(n,p),
\qquad
\mathbb E[W_i]=\sum_{j=1}^{n}\Pr(Z_{ij}=1)=np.
\]

Alternatively, fix column j and count down its B rows:

\[
K_j:=\sum_{i=1}^{B}\mathbf1\{Z_{ij}=1\}
\sim\operatorname{Binomial}(B,p),
\qquad \mathbb E[K_j]=Bp.
\]

Both orders count the same flips:

\[
J_X(U)=\underbrace{\sum_{i=1}^{B}W_i}_{B\text{ row weights}}
=\sum_{i=1}^{B}\sum_{j=1}^{n}\mathbf1\{Z_{ij}=1\}
=\underbrace{\sum_{j=1}^{n}K_j}_{n\text{ column counts}}.
\]

\[
\boxed{\mathbb E[J_X(U)]=B(np)=n(Bp)=Bnp.}
\]

Each realized distance is an integer; its expectation may be noninteger.

## 5. Three data conditions

| Condition | p | Role |
|---|---|---|
| Repeated template | \(0\) | Exact sharing: \(X_i=U\) for every row |
| Template with small changes | Selected small positive values | Main reference-selection study; larger values below \(1/2\) may examine the transition |
| Independent uniform bits | \(1/2\) | All \(Bn\) input bits are independent and fair |

These are three conditions within one generator. At \(p=1\), every row would equal the same complement of U, so the random endpoint is \(p=1/2\). Multiple-template mixtures are outside this round.

## 6. Entropy of the source model

This section applies Shannon entropy [1] and standard conditional-entropy
identities [2] to the project's generator. The batch-specific formulas
follow from the distribution and independence assumptions above.

Entropy describes uncertainty across draws from the generator. All logarithms below are base two; entropy is measured in bits. Define

\[
h_2(p)=-p\log_2p-(1-p)\log_2(1-p),\qquad 0\log_2 0:=0.
\]

Given U, XOR is reversible and the flip indicators are independent:

\[
\boxed{H(X\mid U)=H(Z)=\sum_{i=1}^{B}\sum_{j=1}^{n}H(Z_{ij})=Bn\,h_2(p).}
\]

The template has n independent fair bits:

\[
H(U_j)=h_2(1/2)=1,
\qquad
H(U)=\underbrace{\sum_{j=1}^{n}H(U_j)}_{\text{independence}}=n.
\]

Here \(H(X\mid U)\) measures uncertainty in the batch when the template is known; \(H(U\mid X)\) measures uncertainty in the template after observing the batch. The chain rule gives

\[
\begin{aligned}
H(U,X)&=H(U)+H(X\mid U)=n+Bn\,h_2(p),\\
H(U,X)&=H(X)+H(U\mid X),
\end{aligned}
\]

\[
\boxed{H(X)=n+Bn\,h_2(p)-H(U\mid X).}
\]

\[
\begin{aligned}
p=0:&\quad X_i=U\Rightarrow H(U\mid X)=0
\Rightarrow H(X)=n,\\
p=\tfrac12:&\quad U\perp X\Rightarrow H(U\mid X)=n
\Rightarrow H(X)=Bn.
\end{aligned}
\]

Every individual row is uniform: \(H(X_i)=n\) for all p. The changing structure is dependence between rows. Source entropy concerns average description length under the applicable coding assumptions, not the exact size of one file.

## 7. Generation versus reference selection

Let R be a deterministic reference-selection rule:

\[
R:\mathbb F_2^{B\times n}\longrightarrow\mathbb F_2^n,
\qquad X\longmapsto R(X).
\]

R is the rule; R(X) is the resulting n-bit reference. Examples: \(R_{\mathrm{first}}(X)=X_1\); \(R_{\mathrm{maj}}(X)\) takes the majority bit of each column, with ties set to zero.

\[
\underbrace{Z_i=X_i\oplus U}_{\text{generation flips}},
\qquad
\underbrace{D_i=X_i\oplus R(X)}_{\text{stored differences}},
\quad R(X)\in\mathbb F_2^n.
\]

For a realized batch x, \(r=R(x)\) and \(\delta_i=x_i\oplus r\), matching the mathematical method. The selector receives X and its dimensions; U and Z are diagnostic information only. A data-selected reference need not equal U. Its differences need not be iid Bernoulli(p), so \(Bn\,h_2(p)\) is not their assumed entropy or encoded length.

## 8. Generation procedure and open settings

Draw U → independently draw Z → form X → retain the batch → compare all methods on the same ordered X.

Each new batch redraws U and Z. Keep generated outcomes without filtering on majority recovery, reference membership, or duplicate rows.

Pilot B, n, p levels, and batch counts are recorded in the [Phase 1 outline](../experiment/PHASE1_EXPERIMENT_DRAFT_V1.md#pilot-configuration). The seed scheme and generated-data file representation are specified in the [run settings](../experiment/PHASE1_RUN_SETTINGS.md).

## References

1. Shannon (1948). [A Mathematical Theory of Communication](https://people.math.harvard.edu/~ctm/home/text/others/shannon/entropy/entropy.pdf), Part I, Sections 6 and 9.
2. Cover and Thomas (2006). [Elements of Information Theory](https://onlinelibrary.wiley.com/doi/book/10.1002/047174882X), 2nd ed.: Example 2.1.1 (p. 15), chain rule in §2.2 (p. 17), expected code-length bound in §5.3 (p. 111), and binary symmetric channel in §7.1.4 (p. 187).
