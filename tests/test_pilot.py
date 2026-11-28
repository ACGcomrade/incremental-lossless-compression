import json
from hashlib import sha256
from pathlib import Path

import numpy as np
import pytest

from reference_delta import pilot
from reference_delta.codecs import ALL_METHODS, ALL_REFERENCE_METHODS, decode
from reference_delta.data import generate_batch


@pytest.fixture
def small_config():
    project = Path(__file__).resolve().parents[1]
    config = json.loads(
        (project / "experiment" / "phase1-pilot.json").read_text(
            encoding="utf-8"
        )
    )
    config.update(
        B=3,
        n_bits=9,
        p_indices=[0, 10],
        batches_per_p=1,
    )
    config["timing"].update(warmup_runs=0, repeats=1)
    return config


def test_small_pilot_preserves_inputs_and_reports(tmp_path, small_config):
    directory = pilot.run_pilot(small_config, tmp_path)
    manifest = json.loads(
        (directory / "manifest.json").read_text(encoding="utf-8")
    )

    assert manifest["status"] == "complete"
    assert manifest["schema_version"] == 2
    assert manifest["completed_batches"] == 2
    assert manifest["method_results"] == 10
    assert manifest["timing_records"] == 10
    assert len(manifest["reports"]) == 2
    assert set(manifest["report_sha256"]) == set(manifest["reports"])

    for relative in manifest["reports"]:
        assert manifest["report_sha256"][relative] == sha256((directory / relative).read_bytes()).hexdigest()
        report = json.loads(
            (directory / relative).read_text(encoding="utf-8")
        )
        metadata = report["metadata"]
        content = (directory / report["input"]["path"]).read_bytes()

        expected = generate_batch(
            metadata["B"],
            metadata["n_bits"],
            metadata["k"],
            metadata["batch_index"],
            root_seed=metadata["root_seed"],
            stage_id=metadata["stage_id"],
            p_denominator=metadata["p_denominator"],
        )["X"]

        assert sha256(content).hexdigest() == report["input"]["sha256"]
        assert np.array_equal(decode(content, "raw"), expected)
        assert all(row["roundtrip_ok"] for row in report["results"])

    for relative, fingerprint in manifest["source_sha256"].items():
        content = (directory / "source" / relative).read_bytes()
        assert sha256(content).hexdigest() == fingerprint


def test_failed_pilot_retains_input_and_status(
    tmp_path, small_config, monkeypatch
):
    def fail(*args, **kwargs):
        raise RuntimeError("Deliberate measurement failure")

    monkeypatch.setattr(pilot, "measure_batch", fail)

    with pytest.raises(RuntimeError, match="Deliberate measurement failure"):
        pilot.run_pilot(small_config, tmp_path)

    directory = next(tmp_path.iterdir())
    manifest = json.loads(
        (directory / "manifest.json").read_text(encoding="utf-8")
    )

    assert manifest["status"] == "failed"
    assert manifest["schema_version"] == 2
    assert manifest["report_sha256"] == {}
    assert manifest["completed_batches"] == 0
    assert manifest["current_batch"] == "stage0_k0_batch0"
    assert "Deliberate measurement failure" in manifest["error"]
    assert len(list((directory / "inputs").glob("*.bin"))) == 1


def test_eight_method_pilot_cli_preserves_same_batch_and_resources(tmp_path):
    project = Path(__file__).resolve().parents[1]
    config = json.loads(
        (project / "experiment" / "phase1-zlib-differences.json").read_text(
            encoding="utf-8"
        )
    )
    assert config["run_kind"] == "pilot"
    assert config["random"]["stage_id"] == 1
    assert config["methods"] == list(ALL_METHODS)
    config.update(B=3, n_bits=9, p_indices=[0, 10], batches_per_p=1)
    config["timing"].update(warmup_runs=0, repeats=1)
    config_path = tmp_path / "small-comparison.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    output_root = tmp_path / "comparison-runs"

    # Exercise the CLI with a tiny exploratory pilot, never the full grid.
    pilot.main(["--config", str(config_path), "--output-root", str(output_root)])
    directory = next(output_root.iterdir())
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    assert json.loads((directory / "config.json").read_text(encoding="utf-8")) == config
    assert manifest["status"] == "complete"
    assert manifest["expected_batches"] == manifest["completed_batches"] == 2
    assert manifest["method_results"] == manifest["timing_records"] == 16
    assert len(manifest["reports"]) == 2

    for relative in manifest["reports"]:
        report = json.loads((directory / relative).read_text(encoding="utf-8"))
        metadata = report["metadata"]
        assert metadata["stage_id"] == 1
        assert report["codec_settings"]["methods"] == list(ALL_METHODS)
        assert report["decoder_package"] == manifest["decoder_package"]
        content = (directory / report["input"]["path"]).read_bytes()
        expected = generate_batch(
            3, 9, metadata["k"], 0,
            root_seed=config["random"]["root_seed"], stage_id=1,
            p_denominator=config["p_denominator"],
        )["X"]
        assert sha256(content).hexdigest() == report["input"]["sha256"]
        assert np.array_equal(decode(content, "raw"), expected)
        rows = {row["method"]: row for row in report["results"]}
        assert len(rows) == 8
        assert all(row["roundtrip_ok"] for row in rows.values())
        counts = expected.sum(axis=0, dtype=np.uint64)
        minimum_J = int(np.minimum(counts, 3 - counts).sum())
        assert rows["majority_zlib"]["hamming_cost"] == minimum_J
        assert rows["first_zlib"]["hamming_cost"] == rows["first"]["hamming_cost"]
        assert all(rows[method]["hamming_cost"] >= minimum_J for method in ALL_REFERENCE_METHODS)
        assert rows["best_observed_zlib"]["archive_bytes"] <= rows["first_zlib"]["archive_bytes"]
        # The tiny compressed archives expand; no raw fallback or fixed-length
        # assertion may silently turn the new formats into the old baseline.
        assert rows["first_zlib"]["archive_bytes"] > rows["first"]["archive_bytes"]
        for row in rows.values():
            assert row["encode_input_payload_bytes"] == expected.nbytes
            assert row["decode_input_payload_bytes"] == row["archive_bytes"]
            for direction in ("encode", "decode"):
                assert row[f"{direction}_input_plus_traced_peak_bytes"] == (
                    row[f"{direction}_input_payload_bytes"]
                    + row[f"{direction}_peak_traced_bytes"]
                )
            assert row["total_delivery_bytes"] == (
                row["archive_bytes"] + manifest["decoder_package"]["bytes"]
            )

    for relative, fingerprint in manifest["source_sha256"].items():
        assert sha256((directory / "source" / relative).read_bytes()).hexdigest() == fingerprint


@pytest.mark.parametrize("methods", [
    list(ALL_METHODS[:-1]),
    [*ALL_METHODS, "raw"],
    [*ALL_METHODS[:-1], "unknown"],
])
def test_pilot_rejects_partial_or_duplicate_method_sets(tmp_path, small_config, methods):
    small_config["methods"] = methods
    with pytest.raises(ValueError, match="five baseline methods or all eight"):
        pilot.run_pilot(small_config, tmp_path)
    assert list(tmp_path.iterdir()) == []
