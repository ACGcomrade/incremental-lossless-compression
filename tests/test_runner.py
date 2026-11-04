import numpy as np

from reference_delta.codecs import METHODS, REFERENCE_METHODS
from reference_delta.data import generate_batch
from reference_delta.runner import run_batch

import json
from statistics import median

from reference_delta import runner


def test_one_batch_produces_five_valid_results():
    batch = generate_batch(3, 9, k=0, batch_index=0)
    original = batch["X"].copy()

    report = run_batch(batch)
    rows = {row["method"]: row for row in report["results"]}

    assert list(rows) == list(METHODS)
    assert report["metadata"] == batch["metadata"]
    assert report["raw_archive_bytes"] == 12
    assert rows["raw"]["archive_bytes"] == 12

    for row in rows.values():
        assert row["roundtrip_ok"]
        assert row["archive_ratio"] == row["archive_bytes"] / 12

    for method in REFERENCE_METHODS:
        assert rows[method]["archive_bytes"] == 14
        assert rows[method]["hamming_cost"] == 0

    assert rows["raw"]["hamming_cost"] is None
    assert rows["zlib"]["hamming_cost"] is None
    assert np.array_equal(batch["X"], original)


def test_reported_reference_costs_match_the_math():
    batch = generate_batch(4, 9, k=10, batch_index=0)
    X = batch["X"]

    report = run_batch(batch)
    rows = {row["method"]: row for row in report["results"]}

    column_ones = X.sum(axis=0)
    expected_majority_cost = int(
        np.minimum(column_ones, X.shape[0] - column_ones).sum()
    )

    assert rows["majority"]["hamming_cost"] == expected_majority_cost
    assert (
        rows["majority"]["hamming_cost"]
        <= rows["first"]["hamming_cost"]
    )
    assert (
        rows["best_observed"]["hamming_cost"]
        == rows["first"]["hamming_cost"]
    )

def test_timing_records_warmup_and_order(monkeypatch):
    batch = generate_batch(3, 9, k=2, batch_index=0)
    calls = {method: 0 for method in METHODS}
    original_encode = runner.encode

    def counted_encode(X, method, **kwargs):
        calls[method] += 1
        return original_encode(X, method, **kwargs)

    monkeypatch.setattr(runner, "encode", counted_encode)

    report = runner.measure_batch(batch)
    timings = report["timings"]

    assert len(timings) == 25

    for method in METHODS:
        # One initial check, one warmup, five measured calls.
        assert calls[method] == 7

    methods = list(METHODS)
    for repeat in range(5):
        observed_order = [
            sample["method"] for sample in timings
            if sample["repeat"] == repeat
        ]
        assert observed_order == methods[repeat:] + methods[:repeat]

    for row in report["results"]:
        samples = [
            sample for sample in timings
            if sample["method"] == row["method"]
        ]
        assert len(samples) == 5
        assert all(sample["encode_ns"] >= 0 for sample in samples)
        assert all(sample["decode_ns"] >= 0 for sample in samples)
        assert row["encode_median_ns"] == median(
            sample["encode_ns"] for sample in samples
        )
        assert row["decode_median_ns"] == median(
            sample["decode_ns"] for sample in samples
        )


def test_report_survives_json_roundtrip(tmp_path):
    batch = generate_batch(3, 9, k=2, batch_index=0)
    report = runner.measure_batch(batch, warmup_runs=0, repeats=1)

    path = runner.save_report(report, tmp_path)

    with path.open(encoding="utf-8") as file:
        restored = json.load(file)

    assert restored == report