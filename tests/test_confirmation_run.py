"""Small confirmation runs validate data integrity and order, not performance."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import shutil

import numpy as np
import pytest

from reference_delta import pilot
from reference_delta.codecs import ALL_METHODS, METHODS, decode, encode
from reference_delta.data import generate_batch


@pytest.fixture
def confirmation_config():
    config = json.loads(
        (Path(__file__).resolve().parents[1] / "experiment" / "phase1-zlib-differences.json").read_text()
    )
    config.update(
        run_kind="confirmation", B=3, n_bits=9,
        p_indices=[0, 1, 2], p_denominator=20, batches_per_p=2,
        batch_order={"kind": "shuffled_p_blocks", "seed": 20261110},
    )
    config.pop("protocol_file", None)
    config.pop("analysis", None)
    # Tests never consume the production confirmation stage's input identities.
    config["random"]["stage_id"] = 99
    config["timing"].update(warmup_runs=0, repeats=1)
    return config


@pytest.fixture
def local_project(tmp_path, monkeypatch):
    original = pilot.PROJECT
    project = tmp_path / "project"
    for source in (original / "src" / "reference_delta").glob("*.py"):
        destination = project / source.relative_to(original)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
    for name in ("pyproject.toml", "uv.lock", ".python-version"):
        if (original / name).is_file():
            shutil.copyfile(original / name, project / name)
    (project / "experiment").mkdir()
    monkeypatch.setattr(pilot, "PROJECT", project)
    return project


def test_schedule_is_complete_reproducible_and_independent_of_input_seeds(
    confirmation_config,
):
    config = confirmation_config
    config.update(p_indices=list(range(11)), batches_per_p=3)
    schedule = pilot.build_batch_schedule(config)
    assert schedule == pilot.build_batch_schedule(config)
    assert len(schedule) == 33
    assert {(row["k"], row["batch_index"]) for row in schedule} == {
        (k, batch_index) for k in range(11) for batch_index in range(3)
    }
    for batch_index in range(3):
        block = schedule[batch_index * 11:(batch_index + 1) * 11]
        assert {row["batch_index"] for row in block} == {batch_index}
        assert sorted(row["k"] for row in block) == list(range(11))
    changed_inputs = deepcopy(config)
    changed_inputs["random"].update(root_seed=12345, stage_id=100)
    assert pilot.build_batch_schedule(changed_inputs) == schedule
    changed_order = deepcopy(config)
    changed_order["batch_order"]["seed"] += 1
    assert pilot.build_batch_schedule(changed_order) != schedule


def test_legacy_schedule_keeps_configured_p_order(confirmation_config):
    config = confirmation_config
    config.pop("batch_order")
    config.update(p_indices=[2, 0, 1], batches_per_p=2)
    expected = [
        {"k": k, "batch_index": batch_index}
        for k in [2, 0, 1] for batch_index in range(2)
    ]
    assert pilot.build_batch_schedule(config) == expected
    config["batch_order"] = {"kind": "grouped_by_p"}
    assert pilot.build_batch_schedule(config) == expected


@pytest.mark.parametrize("updates", [
    {"run_kind": "unknown"},
    {"batch_order": {"kind": "unknown"}},
    {"batch_order": {"kind": "grouped_by_p"}},
    {"batch_order": {"kind": "shuffled_p_blocks"}},
    {"batch_order": {"kind": "shuffled_p_blocks", "seed": -1}},
    {"batch_order": {"kind": "shuffled_p_blocks", "seed": True}},
    {"batch_order": {"kind": "shuffled_p_blocks", "seed": 1, "typo": 2}},
    {"methods": list(METHODS)},
    {"p_indices": [0, 0]},
])
def test_invalid_confirmation_is_rejected_before_output(
    tmp_path, confirmation_config, updates,
):
    confirmation_config.update(updates)
    output = tmp_path / "runs"
    with pytest.raises(ValueError):
        pilot.run_pilot(confirmation_config, output)
    assert not output.exists()


def test_minimal_confirmation_cli_preserves_data_without_protocol(
    local_project, confirmation_config, monkeypatch, capsys,
):
    config = confirmation_config
    assert "protocol_file" not in config
    config_path = local_project / "experiment" / "confirmation.json"
    # Preserve the actual source bytes, including its chosen formatting.
    config_bytes = json.dumps(config, separators=(",", ":")).encode() + b"\n"
    config_path.write_bytes(config_bytes)
    output = local_project / "experiment" / "results" / "confirmation"
    original_measure = pilot.measure_batch
    measured = []

    def inspect_prepared_run(batch, **kwargs):
        directory = next(output.iterdir())
        manifest = json.loads((directory / "manifest.json").read_text())
        assert manifest["status"] == "running"
        assert manifest["current_schedule_index"] == len(measured)
        assert (directory / "config.json").read_bytes() == config_bytes
        assert manifest["protocol"] is None
        assert not (directory / "protocol").exists()
        assert (directory / manifest["schedule_file"]).is_file()
        measured.append((batch["metadata"]["k"], batch["metadata"]["batch_index"]))
        return original_measure(batch, **kwargs)

    monkeypatch.setattr(pilot, "measure_batch", inspect_prepared_run)
    pilot.main(["--config", str(config_path)])
    directory = next(output.iterdir())
    manifest = json.loads((directory / "manifest.json").read_text())
    assert manifest["run_kind"] == "confirmation"
    assert manifest["schema_version"] == 2
    assert manifest["status"] == "complete"
    assert manifest["completed_batches"] == manifest["expected_batches"] == 6
    assert manifest["method_results"] == manifest["timing_records"] == 48
    assert manifest["current_batch"] is None
    assert manifest["current_schedule_index"] is None
    assert manifest["batch_order"] == config["batch_order"]
    schedule = json.loads((directory / "schedule.json").read_text())
    assert schedule["batches"] == pilot.build_batch_schedule(config)
    assert schedule["batch_order"] == manifest["batch_order"]
    assert schedule["bit_generator"] == "PCG64"
    assert measured == [(row["k"], row["batch_index"]) for row in schedule["batches"]]
    assert sha256(config_bytes).hexdigest() == manifest["config_sha256"]
    assert sha256((directory / "schedule.json").read_bytes()).hexdigest() == manifest["schedule_sha256"]
    assert manifest["protocol"] is None
    assert set(manifest["report_sha256"]) == set(manifest["reports"])

    for sequence_index, (relative, entry) in enumerate(zip(manifest["reports"], schedule["batches"])):
        assert sha256((directory / relative).read_bytes()).hexdigest() == manifest["report_sha256"][relative]
        report = json.loads((directory / relative).read_text())
        assert report["execution"] == {
            "sequence_index": sequence_index, "run_kind": "confirmation",
            "batch_order_kind": "shuffled_p_blocks",
        }
        metadata = report["metadata"]
        assert (metadata["k"], metadata["batch_index"]) == (entry["k"], entry["batch_index"])
        assert metadata["stage_id"] == 99
        assert report["codec_settings"]["methods"] == list(ALL_METHODS)
        assert all(row["roundtrip_ok"] for row in report["results"])
        expected = generate_batch(
            3, 9, entry["k"], entry["batch_index"],
            root_seed=config["random"]["root_seed"], stage_id=99, p_denominator=20,
        )["X"]
        content = (directory / report["input"]["path"]).read_bytes()
        assert sha256(content).hexdigest() == report["input"]["sha256"]
        assert np.array_equal(decode(content, "raw"), expected)
        for row in report["results"]:
            archive = encode(
                expected, row["method"],
                zlib_level=config["zlib"]["level"], zlib_wbits=config["zlib"]["wbits"],
            )
            assert row["archive_sha256"] == sha256(archive).hexdigest()
    for relative, fingerprint in manifest["source_sha256"].items():
        assert sha256((directory / "source" / relative).read_bytes()).hexdigest() == fingerprint
        assert sha256((local_project / relative).read_bytes()).hexdigest() == fingerprint
    text = capsys.readouterr().out
    assert "Run kind: confirmation" in text
    assert "Saved run:" in text


@pytest.mark.parametrize("target", [
    "config_snapshot", "schedule_snapshot", "config_source", "supplied_configuration",
])
def test_changed_configuration_or_schedule_marks_confirmation_failed(
    tmp_path, local_project, confirmation_config, monkeypatch, target,
):
    config = confirmation_config
    config.update(p_indices=[0], batches_per_p=1)
    config_path = local_project / "experiment" / "confirmation.json"
    config_path.write_text(json.dumps(config))
    output = tmp_path / "runs"
    original_measure = pilot.measure_batch

    def change_after_measurement(batch, **kwargs):
        report = original_measure(batch, **kwargs)
        directory = next(output.iterdir())
        paths = {
            "config_snapshot": directory / "config.json",
            "schedule_snapshot": directory / "schedule.json",
            "config_source": config_path,
        }
        if target == "supplied_configuration":
            config["B"] += 1
        else:
            changed = paths[target]
            previous = changed.read_bytes() if changed.exists() else b""
            changed.write_bytes(previous + b"\nchanged\n")
        return report

    monkeypatch.setattr(pilot, "measure_batch", change_after_measurement)
    with pytest.raises(RuntimeError, match="changed during the run"):
        pilot.run_pilot(config, output, config_file=config_path)
    directory = next(output.iterdir())
    manifest = json.loads((directory / "manifest.json").read_text())
    assert manifest["status"] == "failed"
    assert manifest["completed_batches"] == 1
    assert "changed during the run" in manifest["error"]


def test_modified_report_prevents_successful_completion(
    tmp_path, local_project, confirmation_config, monkeypatch,
):
    config = confirmation_config
    config.update(p_indices=[0], batches_per_p=2)
    output = tmp_path / "runs"
    original_save = pilot.save_report
    saved = []

    def change_previous_report(report, directory):
        path = original_save(report, directory)
        if saved:
            # Even a valid JSON whitespace edit must invalidate the full-file hash.
            saved[0].write_bytes(saved[0].read_bytes() + b"\n")
        saved.append(path)
        return path

    monkeypatch.setattr(pilot, "save_report", change_previous_report)
    with pytest.raises(RuntimeError, match="Report .* changed during the run"):
        pilot.run_pilot(config, output)
    directory = next(output.iterdir())
    manifest = json.loads((directory / "manifest.json").read_text())
    assert manifest["status"] == "failed"
    assert manifest["completed_batches"] == 2
    assert set(manifest["report_sha256"]) == set(manifest["reports"])
    first = manifest["reports"][0]
    assert manifest["report_sha256"][first] != sha256((directory / first).read_bytes()).hexdigest()


def test_invalid_analysis_settings_are_rejected_before_output(
    tmp_path, confirmation_config,
):
    analysis = json.loads(
        (Path(__file__).resolve().parents[1] / "experiment" / "phase1-experiment.json").read_text()
    )["analysis"]
    analysis["bootstrap"]["confidence"] = 2
    confirmation_config.update(
        analysis=analysis, p_indices=[10], p_denominator=100, batches_per_p=1,
    )
    output = tmp_path / "runs"
    with pytest.raises(ValueError, match="confidence"):
        pilot.run_pilot(confirmation_config, output)
    assert not output.exists()


@pytest.mark.parametrize("protocol_file", [None, "experiment/missing.md", "../outside.tex"])
def test_legacy_protocol_reference_does_not_affect_run(
    tmp_path, local_project, confirmation_config, protocol_file,
):
    config = confirmation_config
    config.update(p_indices=[1], batches_per_p=1, protocol_file=protocol_file)
    directory = pilot.run_pilot(config, tmp_path / "runs")
    manifest = json.loads((directory / "manifest.json").read_text())
    assert manifest["status"] == "complete"
    assert manifest["protocol"] is None
    assert not (directory / "protocol").exists()
    assert json.loads((directory / "config.json").read_text())["protocol_file"] == protocol_file
    report = json.loads((directory / manifest["reports"][0]).read_text())
    expected = generate_batch(
        3, 9, 1, 0, root_seed=config["random"]["root_seed"],
        stage_id=99, p_denominator=20,
    )["X"]
    assert np.array_equal(decode((directory / report["input"]["path"]).read_bytes(), "raw"), expected)
    assert all(row["roundtrip_ok"] for row in report["results"])


@pytest.mark.parametrize("keep_sources", [True, False])
def test_missing_source_attachments_do_not_block_run_or_analysis(
    tmp_path, local_project, confirmation_config, keep_sources,
):
    from reference_delta.analysis import load_run

    for name in ("pyproject.toml", "uv.lock", ".python-version"):
        (local_project / name).unlink(missing_ok=True)
    if not keep_sources:
        shutil.rmtree(local_project / "src")
    confirmation_config.update(p_indices=[0], batches_per_p=1)
    directory = pilot.run_pilot(confirmation_config, tmp_path / "runs")
    manifest = json.loads((directory / "manifest.json").read_text())
    assert manifest["status"] == "complete"
    assert bool(manifest["source_sha256"]) is keep_sources
    assert all(path.startswith("src/") for path in manifest["source_sha256"])
    loaded = load_run(directory)
    assert loaded["audit"]["batches"] == 1
    assert loaded["audit"]["recovery_checks"] == len(ALL_METHODS)


@pytest.mark.parametrize("target", [
    "snapshot_removed", "original_removed", "original_changed", "source_added",
])
def test_source_attachment_changes_do_not_block_run(
    tmp_path, local_project, confirmation_config, monkeypatch, target,
):
    config = confirmation_config
    config.update(p_indices=[0], batches_per_p=1)
    output = tmp_path / "runs"
    original_measure = pilot.measure_batch

    def change_attachment_after_measurement(batch, **kwargs):
        report = original_measure(batch, **kwargs)
        directory = next(output.iterdir())
        source = local_project / "src" / "reference_delta" / "pilot.py"
        if target == "snapshot_removed":
            shutil.rmtree(directory / "source")
        elif target == "original_removed":
            source.unlink()
        elif target == "original_changed":
            source.write_text(source.read_text() + "\n# Modified attachment.\n")
        else:
            source.with_name("added.py").write_text("# New source attachment.\n")
        return report

    monkeypatch.setattr(pilot, "measure_batch", change_attachment_after_measurement)
    directory = pilot.run_pilot(config, output)
    manifest = json.loads((directory / "manifest.json").read_text())
    assert manifest["status"] == "complete"
    assert manifest["completed_batches"] == 1
    report = json.loads((directory / manifest["reports"][0]).read_text())
    assert all(row["roundtrip_ok"] for row in report["results"])
