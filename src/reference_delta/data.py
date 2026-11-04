"""Reproducible batches from the shared-template Bernoulli-flip model."""

import numpy as np


def generate_batch(
    B,
    n_bits,
    k,
    batch_index,
    *,
    root_seed=20261102,
    stage_id=0,
    p_denominator=20,
):
    # Validate the integer parameters and supported dimensions.
    parameters = (
        B, n_bits, k, batch_index,
        root_seed, stage_id, p_denominator,
    )
    for value in parameters:
        if isinstance(value, bool) or not isinstance(value, int):
            raise TypeError("Generation parameters must be Python integers.")

    if not (1 <= B <= 2**32 - 1 and 1 <= n_bits <= 2**32 - 1):
        raise ValueError("B and n_bits must be positive 32-bit dimensions.")

    if p_denominator <= 0 or not (0 <= 2 * k <= p_denominator):
        raise ValueError("The flip probability must be between 0 and 0.5.")

    if root_seed < 0 or stage_id < 0 or batch_index < 0:
        raise ValueError("Seed identifiers must be nonnegative.")

    p = k / p_denominator

    # Give U and Z separate, reproducible random streams.
    seed_key_u = [root_seed, stage_id, k, batch_index, 0]
    seed_key_z = [root_seed, stage_id, k, batch_index, 1]

    seed_u = np.random.SeedSequence(seed_key_u)
    seed_z = np.random.SeedSequence(seed_key_z)

    rng_u = np.random.Generator(np.random.PCG64(seed_u))
    rng_z = np.random.Generator(np.random.PCG64(seed_z))

    # Generate the template, flip indicators, and observed matrix.
    U = rng_u.integers(0, 2, size=n_bits, dtype=np.uint8)
    Z = (rng_z.random((B, n_bits)) < p).astype(np.uint8)
    X = U ^ Z

    return {
        "X": X,
        "U": U,
        "Z": Z,
        "metadata": {
            "B": B,
            "n_bits": n_bits,
            "k": k,
            "p": p,
            "p_denominator": p_denominator,
            "batch_index": batch_index,
            "root_seed": root_seed,
            "stage_id": stage_id,
            "bit_generator": "PCG64",
            "numpy_version": np.__version__,
            "seed_key_u": seed_key_u,
            "seed_key_z": seed_key_z,
        },
    }