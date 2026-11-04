import json
from hashlib import sha256
from pathlib import Path

import numpy as np
import pytest

from reference_delta import pilot
from reference_delta.codecs import decode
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
    assert manifest["completed_batches"] == 2
    assert manifest["method_results"] == 10
    assert manifest["timing_records"] == 10
    assert len(manifest["reports"]) == 2

    for relative in manifest["reports"]:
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
    assert manifest["completed_batches"] == 0
    assert manifest["current_batch"] == "stage0_k0_batch0"
    assert "Deliberate measurement failure" in manifest["error"]
    assert len(list((directory / "inputs").glob("*.bin"))) == 1