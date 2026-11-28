"""Deterministic replay, honest legacy coverage, and read-only output boundaries."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

from reference_delta.analysis import load_run
from reference_delta.codecs import ALL_METHODS, ALL_REFERENCE_METHODS, encode, extract_reference, hamming_cost
from reference_delta.data import generate_batch
from reference_delta.replay import ReplayVerificationError, main, replay_run


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def refresh_hashes(root):
    manifest = read_json(root / "manifest.json")
    if "config_sha256" in manifest:
        manifest["config_sha256"] = sha256((root / "config.json").read_bytes()).hexdigest()
    if "report_sha256" in manifest:
        manifest["report_sha256"] = {
            relative: sha256((root / relative).read_bytes()).hexdigest()
            for relative in manifest["reports"]
        }
    write_json(root / "manifest.json", manifest)


@pytest.fixture
def saved_run(tmp_path):
    """Real small data/codecs, synthetic saved timings; no measurement or source copies."""
    root = tmp_path / "saved-run"
    root.mkdir()
    config = {
        "run_kind": "pilot", "B": 3, "n_bits": 17, "p_indices": [0, 5],
        "p_denominator": 10, "batches_per_p": 2, "methods": list(ALL_METHODS),
        "random": {"root_seed": 123, "stage_id": 99, "bit_generator": "PCG64"},
        "zlib": {"level": 1, "wbits": 9}, "batch_order": {"kind": "grouped_by_p"},
        "timing": {"warmup_runs": 0, "repeats": 3, "clock": "perf_counter_ns",
                   "summary": "median", "method_order": "rotate_per_repeat"},
    }
    write_json(root / "config.json", config)
    keys = [(k, b) for k in config["p_indices"] for b in range(config["batches_per_p"])]
    schedule = {"version": 1, "bit_generator": "PCG64", "batch_order": config["batch_order"],
                "batches": [{"k": k, "batch_index": b} for k, b in keys]}
    write_json(root / "schedule.json", schedule)
    package = {"bytes": 3, "files": [{"path": "reference_delta/codecs.py", "bytes": 3,
                                      "sha256": sha256(b"abc").hexdigest()}]}
    report_files = []
    for sequence_index, (k, b) in enumerate(keys):
        batch = generate_batch(config["B"], config["n_bits"], k, b, root_seed=123,
                               stage_id=99, p_denominator=10)
        X = batch["X"]
        archives = {method: encode(X, method, zlib_level=1, zlib_wbits=9) for method in ALL_METHODS}
        raw = archives["raw"]
        input_path = root / f"input-{k}-{b}.bin"
        input_path.write_bytes(raw)
        timings = []
        for repeat in range(3):
            order = ALL_METHODS[repeat:] + ALL_METHODS[:repeat]
            for position, method in enumerate(order):
                index = ALL_METHODS.index(method)
                timings.append({"method": method, "repeat": repeat, "order_position": position,
                                "encode_ns": 100 + index + repeat, "decode_ns": 200 + index + repeat})
        rows = []
        for index, method in enumerate(ALL_METHODS):
            archive = archives[method]
            cost = (hamming_cost(X, extract_reference(archive, method, zlib_wbits=9))
                    if method in ALL_REFERENCE_METHODS else None)
            rows.append({
                "method": method, "archive_bytes": len(archive), "archive_ratio": len(archive) / len(raw),
                "archive_sha256": sha256(archive).hexdigest(), "hamming_cost": cost, "roundtrip_ok": True,
                "encode_median_ns": 101 + index, "decode_median_ns": 201 + index,
                "encode_input_payload_bytes": X.nbytes, "decode_input_payload_bytes": len(archive),
                "encode_peak_traced_bytes": 7, "decode_peak_traced_bytes": 8,
                "encode_input_plus_traced_peak_bytes": X.nbytes + 7,
                "decode_input_plus_traced_peak_bytes": len(archive) + 8,
                "decoder_package_bytes": 3, "packaging_bytes": 0, "total_delivery_bytes": len(archive) + 3,
            })
        relative = f"batch-{k}-{b}.json"
        report_files.append(relative)
        write_json(root / relative, {
            "metadata": batch["metadata"], "raw_archive_bytes": len(raw),
            "input": {"path": input_path.name, "bytes": len(raw), "sha256": sha256(raw).hexdigest()},
            "codec_settings": {"methods": list(ALL_METHODS), "zlib_level": 1, "zlib_wbits": 9},
            "timing_settings": config["timing"], "decoder_package": package,
            "memory_measurement": {"calls_per_direction_per_method": 1},
            "results": rows, "timings": timings,
            "execution": {"sequence_index": sequence_index, "run_kind": "pilot",
                          "batch_order_kind": "grouped_by_p"},
            "runtime": {"python": "historical-python", "numpy": np.__version__, "zlib": "historical-zlib",
                        "platform": "historical-platform", "timer_resolution_seconds": 1e-9},
        })
    write_json(root / "manifest.json", {
        "schema_version": 2, "status": "complete", "expected_batches": 4, "completed_batches": 4,
        "method_results": 32, "timing_records": 96, "reports": report_files,
        "source_sha256": {}, "protocol": None, "decoder_package": package,
        "run_kind": "pilot", "batch_order": config["batch_order"], "config_sha256": "",
        "schedule_file": "schedule.json", "schedule_sha256": sha256((root / "schedule.json").read_bytes()).hexdigest(),
        "report_sha256": {},
    })
    refresh_hashes(root)
    return root


def fingerprints(root):
    return {str(path.relative_to(root)): sha256(path.read_bytes()).hexdigest()
            for path in root.rglob("*") if path.is_file()}


def test_replay_all_methods_nondefault_zlib_without_measurements_or_attachments(saved_run, monkeypatch):
    from reference_delta import measurements, runner

    def forbidden(*args, **kwargs):
        raise AssertionError("Replay must not run timing or memory measurements.")

    monkeypatch.setattr(runner, "measure_batch", forbidden)
    monkeypatch.setattr(measurements, "add_resource_metrics", forbidden)
    before = fingerprints(saved_run)
    report = replay_run(saved_run)
    assert report["status"] == "passed"
    assert report["checks"] == {
        "batches_regenerated": 4, "input_bytes_matches": 4, "input_sha256_matches": 4,
        "archive_size_matches": 32, "hamming_cost_matches": 24, "hamming_cost_not_applicable": 8,
        "roundtrip_matches": 32, "archive_sha256_matches": 32, "methods_completed": 32,
    }
    assert report["expected"] == {"batches": 4, "method_results": 32, "archive_hashes_recorded": 32}
    assert report["not_recorded"] == []
    assert report["load_audit"]["report_hashes_verified"] == 4
    assert report["recorded_environments"][0]["comparison"]["python"] == "different"
    assert report["recorded_environments"][0]["comparison"]["numpy"] == "match"
    assert fingerprints(saved_run) == before


@pytest.mark.parametrize("has_schedule", [False, True])
def test_old_run_without_hashes_reports_exact_missing_coverage(saved_run, has_schedule):
    manifest = read_json(saved_run / "manifest.json")
    for key in ("schema_version", "config_sha256", "schedule_sha256", "report_sha256"):
        del manifest[key]
    if not has_schedule:
        del manifest["schedule_file"]
    for relative in manifest["reports"]:
        report = read_json(saved_run / relative)
        for row in report["results"]:
            del row["archive_sha256"]
        write_json(saved_run / relative, report)
    write_json(saved_run / "manifest.json", manifest)
    result = replay_run(saved_run)
    assert result["status"] == "passed"
    assert result["checks"]["roundtrip_matches"] == 32
    assert result["checks"]["archive_sha256_matches"] == 0
    assert result["load_audit"]["report_hash_status"] == "not_recorded"
    missing = result["not_recorded"]
    schedule_kind = "schedule_sha256" if has_schedule else "schedule"
    assert {item["kind"] for item in missing} == {"config_sha256", schedule_kind, "report_sha256", "archive_sha256"}
    assert next(item["files"] for item in missing if item["kind"] == "report_sha256") == manifest["reports"]
    assert sum(len(item["methods"]) for item in missing if item["kind"] == "archive_sha256") == 32


def test_replay_detects_seed_change_even_when_saved_metadata_remains_consistent(saved_run):
    config = read_json(saved_run / "config.json")
    config["random"]["root_seed"] = 124
    write_json(saved_run / "config.json", config)
    manifest = read_json(saved_run / "manifest.json")
    for relative in manifest["reports"]:
        report = read_json(saved_run / relative)
        report["metadata"]["root_seed"] = 124
        report["metadata"]["seed_key_u"][0] = 124
        report["metadata"]["seed_key_z"][0] = 124
        write_json(saved_run / relative, report)
    refresh_hashes(saved_run)
    assert load_run(saved_run)["audit"]["batches"] == 4
    with pytest.raises(ReplayVerificationError, match="Regenerated input bytes") as caught:
        replay_run(saved_run)
    assert caught.value.report["failure"]["check"] == "input_bytes_matches"
    assert caught.value.report["checks"]["roundtrip_matches"] == 0


def test_replay_does_not_silently_ignore_an_unsupported_saved_generator(saved_run):
    config = read_json(saved_run / "config.json")
    config["random"]["bit_generator"] = "MT19937"
    write_json(saved_run / "config.json", config)
    for relative in read_json(saved_run / "manifest.json")["reports"]:
        path = saved_run / relative
        report = read_json(path)
        report["metadata"]["bit_generator"] = "MT19937"
        write_json(path, report)
    refresh_hashes(saved_run)
    with pytest.raises(ReplayVerificationError, match="PCG64") as caught:
        replay_run(saved_run)
    assert caught.value.report["checks"]["batches_regenerated"] == 0


@pytest.mark.parametrize("mutation,match", [
    ("hash", "encoded archive SHA-256"),
    ("size", "encoded archive size"),
    ("cost", "Hamming cost"),
])
def test_replay_checks_recorded_codec_results_beyond_loader_accounting(saved_run, mutation, match):
    path = saved_run / "batch-0-0.json"
    report = read_json(path)
    row = next(row for row in report["results"] if row["method"] == "first_zlib")
    if mutation == "hash":
        row["archive_sha256"] = "0" * 64
    elif mutation == "size":
        row["archive_bytes"] += 1
        row["archive_ratio"] = row["archive_bytes"] / report["raw_archive_bytes"]
        row["decode_input_payload_bytes"] += 1
        row["decode_input_plus_traced_peak_bytes"] += 1
        row["total_delivery_bytes"] += 1
    else:
        row["hamming_cost"] += 1
    write_json(path, report)
    refresh_hashes(saved_run)
    assert load_run(saved_run)["audit"]["batches"] == 4
    with pytest.raises(ReplayVerificationError, match=match) as caught:
        replay_run(saved_run)
    assert caught.value.report["status"] == "failed"
    assert caught.value.report["failure"]["method"] == "first_zlib"


def test_replay_checks_actual_recovery_despite_true_historical_flag(saved_run, monkeypatch):
    from reference_delta import replay
    original = replay.decode

    def wrong_decode(*args, **kwargs):
        result = original(*args, **kwargs)
        result[-1, -1] ^= 1
        return result

    monkeypatch.setattr(replay, "decode", wrong_decode)
    with pytest.raises(ReplayVerificationError, match="complete input matrix") as caught:
        replay_run(saved_run)
    assert caught.value.report["checks"]["roundtrip_matches"] == 0


def test_cli_stdout_and_new_external_report_leave_run_unchanged(saved_run, tmp_path, capsys):
    before = fingerprints(saved_run)
    process = subprocess.run([sys.executable, "-m", "reference_delta.replay", str(saved_run)],
                             capture_output=True, text=True, check=True)
    assert json.loads(process.stdout)["status"] == "passed"
    output = tmp_path / "verification" / "result.json"
    assert main([str(saved_run), "--output", str(output)]) == 0
    assert read_json(output)["checks"]["roundtrip_matches"] == 32
    assert "passed" in capsys.readouterr().out
    assert fingerprints(saved_run) == before


@pytest.mark.parametrize("target", ["inside", "existing", "symlink"])
def test_cli_rejects_output_that_can_overwrite_saved_or_existing_files(saved_run, tmp_path, target):
    before = fingerprints(saved_run)
    if target == "inside":
        output = saved_run / "new-verification.json"
    elif target == "existing":
        output = tmp_path / "keep.json"
        output.write_text("keep", encoding="utf-8")
    else:
        link = tmp_path / "run-link"
        link.symlink_to(saved_run, target_is_directory=True)
        output = link / "new-verification.json"
    with pytest.raises(SystemExit) as caught:
        main([str(saved_run), "--output", str(output)])
    assert caught.value.code == 2
    assert fingerprints(saved_run) == before
    if target == "existing":
        assert output.read_text() == "keep"


def test_cli_writes_failed_verification_without_touching_bad_input(saved_run, tmp_path):
    input_path = saved_run / "input-0-0.bin"
    input_path.write_bytes(b"invalid")
    before = fingerprints(saved_run)
    output = tmp_path / "failed.json"
    assert main([str(saved_run), "--output", str(output)]) == 1
    report = read_json(output)
    assert report["status"] == "failed"
    assert report["failure"]["check"] == "load_run"
    assert report["checks"]["batches_regenerated"] == 0
    assert fingerprints(saved_run) == before
