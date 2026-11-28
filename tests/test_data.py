from hashlib import sha256

import numpy as np
import pytest

from reference_delta.codecs import METHODS, encode, decode
from reference_delta.data import generate_batch


@pytest.mark.parametrize("k,expected_sha256", [
    (0, "30e326c97701e5e3f461281e77b5ddbaa3bb9a285ead1b4f8800c3316ffeb4da"),
    (10, "77f1ffde7d33ffbb0fb12b9e73f449c17248b97bc7fc69e69f4733a17f0f579b"),
    (50, "d62a37eb96f41f8820a7d1f7f8c7646b6bd603f7113d8392ed2b4847bd4cb94c"),
])
def test_generated_input_matches_recorded_confirmation_fingerprint(k, expected_sha256):
    # Fingerprints recorded for batch 0 of run 20261110T071818_549793Z.
    # The test requires neither the local run archive nor its documentation.
    batch = generate_batch(31, 2048, k, 0, root_seed=20261102, stage_id=2, p_denominator=100)
    assert sha256(encode(batch["X"], "raw")).hexdigest() == expected_sha256


def test_repeatability_and_call_order():
    first = generate_batch(3, 9, 2, 0)

    # Generating another batch must not change how batch 0 is reproduced.
    generate_batch(3, 9, 2, 1)
    again = generate_batch(3, 9, 2, 0)

    for name in ("X", "U", "Z"):
        assert np.array_equal(first[name], again[name])

    assert first["metadata"] == again["metadata"]
    assert first["metadata"]["seed_key_u"] == [20261102, 0, 2, 0, 0]
    assert first["metadata"]["seed_key_z"] == [20261102, 0, 2, 0, 1]


def test_zero_probability_repeats_the_template():
    batch = generate_batch(3, 9, 0, 0)

    assert batch["Z"].sum() == 0
    assert (batch["X"] == batch["U"]).all()


def test_shapes_binary_values_and_model():
    for k in (0, 2, 10):
        batch = generate_batch(3, 9, k, 0)

        assert batch["U"].shape == (9,)
        assert batch["Z"].shape == (3, 9)
        assert batch["X"].shape == (3, 9)

        for name in ("X", "U", "Z"):
            values = batch[name]
            assert values.dtype == np.uint8
            assert np.isin(values, [0, 1]).all()

        assert np.array_equal(batch["X"], batch["U"] ^ batch["Z"])
        assert batch["metadata"]["p"] == k / 20


def test_invalid_parameters_are_rejected():
    with pytest.raises(ValueError):
        generate_batch(3, 9, 11, 0)

    with pytest.raises(ValueError):
        generate_batch(0, 9, 2, 0)

    with pytest.raises(ValueError):
        generate_batch(3, 9, 2, -1)

    with pytest.raises(TypeError):
        generate_batch(3, 9, 2.0, 0)


def test_generated_batches_roundtrip_all_methods():
    for k in (0, 2, 10):
        X = generate_batch(3, 9, k, 0)["X"]

        for method in METHODS:
            A = encode(X, method)
            recovered = decode(A, method)
            assert np.array_equal(recovered, X)
