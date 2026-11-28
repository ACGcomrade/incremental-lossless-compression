# Incremental Lossless Compression

This project studies how to reuse stored information to reduce the extra space needed for new data, while keeping every input exactly recoverable.

A new backup or document version often repeats much of the previous one. Keeping earlier versions lets us recover past work and trace changes. The challenge is to preserve the growing history while reducing repeated storage.

## Phase 1 compares shared references on complete batches

Offline experiments compare reference choices on correlated binary records, using uncompressed and zlib-compressed XOR differences. The bit-flip probability $p$ controls how much each record differs from a shared generating template.

![Mean complete archive size across the tested bit-flip probabilities for the eight Phase 1 methods](docs/figures/phase1/archive_bytes_vs_p.png)

Uncompressed differences kept all reference archives at **8,200 bytes**. With zlib, `majority_zlib` produced the smallest mean archives among the eight methods at tested probabilities from $p=0.01$ to $0.38$; `raw` was smallest from $p=0.39$ to $0.50$. [Figure and archive-size results](notebooks/04_phase1_full_experiment_and_analysis.ipynb#4.-Complete-archive-size).

At the fixed example probability $p=0.10$:

| Comparison | Mean archive size reduction | Mean encoding time ratio |
|---|---:|---:|
| `majority_zlib` vs `zlib` | **36.75%** | **4.94×** |
| `best_observed_zlib` vs `first_zlib` | **1.74%** | **33.61×** |

Each time ratio compares the first method with the second. Reference preprocessing saved space in this example; searching all observed references added a small size reduction at a much larger encoding-time cost. [Size and time results (Section 8)](notebooks/04_phase1_full_experiment_and_analysis.ipynb).

[Full results and discussion (Section 13)](notebooks/04_phase1_full_experiment_and_analysis.ipynb).

Phase 1 documents, in suggested reading order (PDF):

1. [Data definition](docs/PHASE1_DATA_DEFINITION.pdf): input model, data generation, and source entropy.
2. [Mathematical method](docs/PHASE1_MATHEMATICAL_METHOD.pdf): reference selection and the majority-rule derivation.
3. [Encoding, decoding, and cost accounting](docs/PHASE1_CODEC_DEFINITION.pdf): algorithms, archive layouts, and storage costs.
4. [Experiment setting](experiment/PHASE1_EXPERIMENT_SETTING.pdf): fixed parameters, comparisons, and measurements.
5. [Reproduction guide](experiment/PHASE1_REPRODUCTION.pdf): environment setup, experiment commands, notebook entry points, and verification.

## Phase 2 will study compression as new records arrive

This phase will study incremental encoding as new records arrive.
