"""Saved-artifact integrity and independent-batch analysis checks."""

from fractions import Fraction
from hashlib import sha256
import json
import math
import struct

import pytest

from reference_delta.analysis import (
    block_entropy_bits, bootstrap_mean_ci, load_run, summary_by_p,
)


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


@pytest.fixture
def saved_run(tmp_path):
    root = tmp_path / "synthetic-run"
    root.mkdir()
    config = {
        "run_kind": "pilot", "B": 1, "n_bits": 1, "p_indices": [0],
        "p_denominator": 20, "batches_per_p": 2,
        "methods": ["raw", "zlib"],
        "random": {"root_seed": 123, "stage_id": 1, "bit_generator": "PCG64"},
        "zlib": {"level": 6, "wbits": 15},
        "timing": {"warmup_runs": 0, "repeats": 3, "clock": "perf_counter_ns",
                   "summary": "median", "method_order": "rotate_per_repeat"},
    }
    write_json(root / "config.json", config)
    files, fingerprints = [], {}
    for name, content in (("__init__.py", b"x"), ("codecs.py", b"abc")):
        relative = "reference_delta/" + name
        path = root / "source" / "src" / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        fingerprint = sha256(content).hexdigest()
        files.append({"path": relative, "bytes": len(content), "sha256": fingerprint})
        fingerprints["src/" + relative] = fingerprint
    package = {"bytes": 4, "files": files}
    report_files = []
    for batch in range(2):
        input_bytes = struct.pack(">II", 1, 1) + bytes([128 * batch])
        input_path = root / f"input{batch}.bin"
        input_path.write_bytes(input_bytes)
        timings = []
        for repeat in range(3):
            methods = config["methods"]
            shift = repeat % 2
            for position, method in enumerate(methods[shift:] + methods[:shift]):
                index = methods.index(method)
                timings.append({"method": method, "repeat": repeat, "order_position": position,
                                "encode_ns": 10 + batch + index + repeat,
                                "decode_ns": 20 + batch + index + repeat})
        rows = []
        for index, method in enumerate(config["methods"]):
            size = 9 if method == "raw" else 10 + batch
            rows.append({
                "method": method, "archive_bytes": size, "archive_ratio": size / 9,
                "hamming_cost": None, "roundtrip_ok": True,
                "encode_median_ns": 11 + batch + index,
                "decode_median_ns": 21 + batch + index,
                "encode_input_payload_bytes": 1, "decode_input_payload_bytes": size,
                "encode_peak_traced_bytes": 12, "decode_peak_traced_bytes": 13,
                "encode_input_plus_traced_peak_bytes": 13,
                "decode_input_plus_traced_peak_bytes": size + 13,
                "decoder_package_bytes": 4, "packaging_bytes": 0,
                "total_delivery_bytes": size + 4,
            })
        report = {
            "metadata": {"B": 1, "n_bits": 1, "k": 0, "batch_index": batch,
                         "p": 0, "p_denominator": 20, **config["random"],
                         "seed_key_u": [123, 1, 0, batch, 0],
                         "seed_key_z": [123, 1, 0, batch, 1]},
            "codec_settings": {"methods": config["methods"], "zlib_level": 6, "zlib_wbits": 15},
            "raw_archive_bytes": 9, "results": rows, "timings": timings,
            "timing_settings": config["timing"], "decoder_package": package,
            "memory_measurement": {"calls_per_direction_per_method": 1},
            "input": {"path": input_path.name, "bytes": 9,
                      "sha256": sha256(input_bytes).hexdigest()},
        }
        report_files.append(f"batch{batch}.json")
        write_json(root / report_files[-1], report)
    manifest = {"status": "complete", "expected_batches": 2, "completed_batches": 2,
                "method_results": 4, "timing_records": 12, "reports": report_files,
                "source_sha256": fingerprints, "decoder_package": package}
    write_json(root / "manifest.json", manifest)
    return root


def test_legacy_load_and_unit_correct_batch_summaries(saved_run):
    run = load_run(saved_run)
    assert run["audit"] == {"batches": 2, "method_results": 4, "timing_records": 12,
                            "recovery_checks": 4, "files_verified": True, "run_kind": "pilot"}
    assert len(run["method_rows"]) == 4
    assert run["method_rows"][0]["report_file"] == "batch0.json"
    assert run["method_rows"][0]["p_denominator"] == 20
    summaries = summary_by_p(run["method_rows"])
    raw = summaries[(Fraction(0), "raw")]
    assert raw["n_batches"] == 2  # Three timing repetitions do not become N=6.
    assert raw["encode_mean_us"] == pytest.approx(0.0115)
    assert raw["encode_sd_us"] == pytest.approx(math.sqrt(0.5) / 1000)
    assert raw["encode_memory_mean_kib"] == 13 / 1024
    assert raw["J_mean"] is None and raw["J_sd"] is None
    zlib = summaries[(Fraction(0), "zlib")]
    assert zlib["size_mean"] == 10.5
    assert zlib["size_sd"] == pytest.approx(math.sqrt(0.5))


@pytest.mark.parametrize("mutation,match", [
    (lambda r: r["metadata"]["seed_key_u"].__setitem__(4, 7), "seed keys"),
    (lambda r: r["timings"][0].__setitem__("repeat", 1), "timing coverage"),
    (lambda r: r["results"][0].__setitem__("roundtrip_ok", False), "recovery"),
    (lambda r: r["results"][0].__setitem__("encode_median_ns", 100), "median"),
    (lambda r: r["results"][0].__setitem__("total_delivery_bytes", 0), "delivery"),
    (lambda r: r["results"][0].__setitem__("encode_input_plus_traced_peak_bytes", 0), "memory"),
])
def test_load_rejects_inconsistent_saved_records(saved_run, mutation, match):
    path = saved_run / "batch0.json"
    report = json.loads(path.read_text())
    mutation(report)
    write_json(path, report)
    with pytest.raises(ValueError, match=match):
        load_run(saved_run)


@pytest.mark.parametrize("relative", ["input0.bin", "source/src/reference_delta/codecs.py"])
def test_load_detects_tampering_but_can_skip_file_hashes(saved_run, relative):
    path = saved_run / relative
    content = path.read_bytes()
    path.write_bytes(content[:-1] + bytes([content[-1] ^ 1]))
    with pytest.raises(ValueError, match="hash"):
        load_run(saved_run)
    assert load_run(saved_run, verify_files=False)["audit"]["files_verified"] is False


def test_confirmation_schedule_and_snapshot_checks(saved_run):
    config_path = saved_run / "config.json"
    config = json.loads(config_path.read_text())
    config.update(run_kind="confirmation", protocol_file="experiment/protocol.md",
                  batch_order={"kind": "shuffled_p_blocks", "seed": 1234})
    write_json(config_path, config)
    manifest_path = saved_run / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    schedule = {"version": 1, "bit_generator": "PCG64", "batch_order": config["batch_order"],
                "batches": [{"k": 0, "batch_index": 1}, {"k": 0, "batch_index": 0}]}
    write_json(saved_run / "schedule.json", schedule)
    protocol_path = saved_run / "protocol" / "protocol.md"
    protocol_path.parent.mkdir()
    protocol_path.write_text("Frozen protocol\n")
    manifest.update(run_kind="confirmation", batch_order=config["batch_order"],
                    config_sha256=sha256(config_path.read_bytes()).hexdigest(),
                    schedule_file="schedule.json",
                    schedule_sha256=sha256((saved_run / "schedule.json").read_bytes()).hexdigest(),
                    protocol={"source_path": config["protocol_file"], "path": "protocol/protocol.md",
                              "sha256": sha256(protocol_path.read_bytes()).hexdigest()})
    manifest["reports"].reverse()
    for index, relative in enumerate(manifest["reports"]):
        path = saved_run / relative
        report = json.loads(path.read_text())
        report["execution"] = {"sequence_index": index, "run_kind": "confirmation",
                               "batch_order_kind": "shuffled_p_blocks"}
        write_json(path, report)
    write_json(manifest_path, manifest)
    assert load_run(saved_run)["audit"]["run_kind"] == "confirmation"
    protocol_path.write_text("Changed protocol\n")
    with pytest.raises(ValueError, match="Protocol snapshot hash"):
        load_run(saved_run)


def test_duplicate_reports_and_missing_batches_are_rejected(saved_run):
    path = saved_run / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["reports"][1] = manifest["reports"][0]
    write_json(path, manifest)
    with pytest.raises(ValueError, match="Duplicate report"):
        load_run(saved_run)


def test_bootstrap_reproducible_constant_and_translation():
    values = [-2, 1, 4, 9, 10]
    a = bootstrap_mean_ci(values, seed=[123, 2, 4], resamples=2000)
    assert a == bootstrap_mean_ci(values, seed=[123, 2, 4], resamples=2000)
    translated = bootstrap_mean_ci([v + 20 for v in values], seed=[123, 2, 4], resamples=2000)
    assert translated == pytest.approx((a[0] + 20, a[1] + 20))
    assert bootstrap_mean_ci([7] * 30, seed=10) == (7, 7)
    with pytest.raises(ValueError, match="finite"):
        bootstrap_mean_ci([1, float("nan")], seed=0)


def test_entropy_matches_endpoints_one_row_and_two_row_distribution():
    assert block_entropy_bits(0, 31, 2048) == 2048
    assert block_entropy_bits(0.5, 31, 2048) == 63488
    assert block_entropy_bits(1, 31, 2048) == 2048
    for p in (0, 0.1, 0.5, 1):
        assert block_entropy_bits(p, 1, 19) == 19
    expected = 3 * (-2 * 0.41 * math.log2(0.41) - 2 * 0.09 * math.log2(0.09))
    assert block_entropy_bits(0.1, 2, 3) == pytest.approx(expected)
    assert block_entropy_bits(0.1, 31, 2048) / 8 == pytest.approx(3977.949021335727)
