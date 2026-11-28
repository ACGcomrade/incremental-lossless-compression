from hashlib import sha256

import numpy as np

from reference_delta.codecs import (
    ALL_METHODS,
    ALL_REFERENCE_METHODS,
    METHODS,
    REFERENCE_METHODS,
)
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


def test_eight_methods_share_input_and_forward_codec_options(monkeypatch):
    batch = generate_batch(5, 73, k=4, batch_index=0, stage_id=1)
    X = batch["X"]
    original = X.copy()
    encode_calls = {method: 0 for method in ALL_METHODS}
    decode_calls = {method: 0 for method in ALL_METHODS}
    extracted_methods = []
    original_encode = runner.encode
    original_decode = runner.decode
    original_extract = runner.extract_reference

    def checked_encode(matrix, method, **kwargs):
        assert matrix is X  # Paired comparisons must share the same batch.
        assert kwargs == {"zlib_level": 1, "zlib_wbits": 9}
        encode_calls[method] += 1
        return original_encode(matrix, method, **kwargs)

    def checked_decode(archive, method, **kwargs):
        assert kwargs == {"zlib_wbits": 9}
        decode_calls[method] += 1
        return original_decode(archive, method, **kwargs)

    def checked_extract(archive, method, **kwargs):
        assert kwargs == {"zlib_wbits": 9}
        extracted_methods.append(method)
        return original_extract(archive, method, **kwargs)

    monkeypatch.setattr(runner, "encode", checked_encode)
    monkeypatch.setattr(runner, "decode", checked_decode)
    monkeypatch.setattr(runner, "extract_reference", checked_extract)

    report = runner.measure_batch(
        batch, methods=ALL_METHODS, zlib_level=1, zlib_wbits=9,
        warmup_runs=1, repeats=2,
    )
    rows = {row["method"]: row for row in report["results"]}
    assert list(rows) == list(ALL_METHODS)
    assert report["codec_settings"] == {
        "methods": list(ALL_METHODS), "zlib_level": 1, "zlib_wbits": 9,
    }
    assert all(row["roundtrip_ok"] for row in rows.values())
    assert set(extracted_methods) == set(ALL_REFERENCE_METHODS)
    assert len(extracted_methods) == 6

    counts = X.sum(axis=0, dtype=np.uint64)
    minimum_J = int(np.minimum(counts, X.shape[0] - counts).sum())
    assert rows["majority"]["hamming_cost"] == minimum_J
    assert rows["majority_zlib"]["hamming_cost"] == minimum_J
    assert rows["first_zlib"]["hamming_cost"] == rows["first"]["hamming_cost"]
    assert all(rows[method]["hamming_cost"] >= minimum_J for method in ALL_REFERENCE_METHODS)
    assert rows["best_observed_zlib"]["archive_bytes"] <= rows["first_zlib"]["archive_bytes"]
    assert rows["raw"]["hamming_cost"] is None
    assert rows["zlib"]["hamming_cost"] is None
    assert np.array_equal(X, original)
    for method, row in rows.items():
        archive = original_encode(X, method, zlib_level=1, zlib_wbits=9)
        assert row["archive_sha256"] == sha256(archive).hexdigest()

    # Initial correctness, one warmup, then two complete E/D measurements.
    assert set(encode_calls.values()) == {4}
    assert set(decode_calls.values()) == {4}
    assert len(report["timings"]) == 16
    methods = list(ALL_METHODS)
    for repeat in range(2):
        samples = [item for item in report["timings"] if item["repeat"] == repeat]
        assert [item["method"] for item in samples] == methods[repeat:] + methods[:repeat]
        assert [item["order_position"] for item in samples] == list(range(8))


def test_archive_hashing_occurs_only_before_timing(monkeypatch):
    batch = generate_batch(3, 9, k=2, batch_index=0, stage_id=99)
    clock_calls = 0
    hashed_archives = []

    def clock():
        nonlocal clock_calls
        clock_calls += 1
        return clock_calls * 10

    def untimed_hash(archive):
        assert clock_calls == 0
        hashed_archives.append(archive)
        return sha256(archive)

    monkeypatch.setattr(runner, "sha256", untimed_hash)
    monkeypatch.setattr(runner, "perf_counter_ns", clock)
    report = runner.measure_batch(batch, methods=ALL_METHODS, warmup_runs=1, repeats=2)

    assert len(hashed_archives) == len(ALL_METHODS)
    assert clock_calls == 4 * 2 * len(ALL_METHODS)
    assert len(report["timings"]) == 2 * len(ALL_METHODS)
    for sample in report["timings"]:
        assert sample["encode_ns"] == sample["decode_ns"] == 10
        assert set(sample) == {"repeat", "order_position", "method", "encode_ns", "decode_ns"}
