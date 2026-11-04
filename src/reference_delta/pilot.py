"""Run and preserve the complete Phase 1 pilot."""

from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from reference_delta.codecs import (
    HEADER_BYTES,
    METHODS,
    REFERENCE_METHODS,
    decode,
    encode,
)
from reference_delta.data import generate_batch
from reference_delta.measurements import (
    add_resource_metrics,
    decoder_package_info,
)
from reference_delta.runner import measure_batch, save_report


PROJECT = Path(__file__).resolve().parents[2]


def write_json(path, value):
    """Replace a JSON file only after its new contents are written."""
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(
        json.dumps(value, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def snapshot_sources(run_directory):
    """Preserve source files and record their SHA-256 fingerprints."""
    paths = sorted((PROJECT / "src" / "reference_delta").glob("*.py"))
    paths += [
        PROJECT / "pyproject.toml",
        PROJECT / "uv.lock",
        PROJECT / ".python-version",
    ]

    fingerprints = {}

    for path in paths:
        relative = path.relative_to(PROJECT)
        content = path.read_bytes()
        destination = run_directory / "source" / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)
        fingerprints[relative.as_posix()] = sha256(content).hexdigest()

    return fingerprints


def run_pilot(config, output_root=None):
    methods = config["methods"]
    timing = config["timing"]
    random = config["random"]

    if set(methods) != set(METHODS) or len(methods) != len(METHODS):
        raise ValueError("The pilot requires each of the five methods once.")

    if random["bit_generator"] != "PCG64":
        raise ValueError("The implemented generator is PCG64.")

    expected_timing = {
        "clock": "perf_counter_ns",
        "summary": "median",
        "method_order": "rotate_per_repeat",
    }
    if any(timing[key] != value for key, value in expected_timing.items()):
        raise ValueError("The timing configuration is not supported.")

    indices = config["p_indices"]
    batches_per_p = config["batches_per_p"]

    if (
        not indices
        or len(indices) != len(set(indices))
        or batches_per_p < 1
    ):
        raise ValueError("Use unique p indices and a positive batch count.")

    if output_root is None:
        output_root = PROJECT / "experiment" / "results" / "pilot"

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    run_directory = Path(output_root).resolve() / timestamp
    run_directory.mkdir(parents=True, exist_ok=False)
    (run_directory / "inputs").mkdir()

    write_json(run_directory / "config.json", config)
    fingerprints = snapshot_sources(run_directory)
    package = decoder_package_info()

    for item in package["files"]:
        if fingerprints["src/" + item["path"]] != item["sha256"]:
            raise RuntimeError("The decoder inventory differs from the snapshot.")

    codec_options = {
        "zlib_level": config["zlib"]["level"],
        "zlib_wbits": config["zlib"]["wbits"],
    }

    manifest = {
        "status": "running",
        "expected_batches": len(indices) * batches_per_p,
        "completed_batches": 0,
        "method_results": 0,
        "timing_records": 0,
        "current_batch": None,
        "reports": [],
        "source_sha256": fingerprints,
        "decoder_package": package,
    }
    manifest_path = run_directory / "manifest.json"
    write_json(manifest_path, manifest)

    try:
        for k in indices:
            for batch_index in range(batches_per_p):
                label = (
                    f"stage{random['stage_id']}_"
                    f"k{k}_batch{batch_index}"
                )
                manifest["current_batch"] = label
                write_json(manifest_path, manifest)

                batch = generate_batch(
                    config["B"],
                    config["n_bits"],
                    k,
                    batch_index,
                    root_seed=random["root_seed"],
                    stage_id=random["stage_id"],
                    p_denominator=config["p_denominator"],
                )
                X = batch["X"]

                # Preserve the input before measuring this batch.
                input_path = run_directory / "inputs" / f"{label}.bin"
                input_bytes = encode(X, "raw")
                input_path.write_bytes(input_bytes)

                if not np.array_equal(
                    decode(input_path.read_bytes(), "raw"), X
                ):
                    raise RuntimeError("The saved input failed recovery.")

                report = measure_batch(
                    batch,
                    methods=methods,
                    warmup_runs=timing["warmup_runs"],
                    repeats=timing["repeats"],
                    **codec_options,
                )
                report = add_resource_metrics(report, batch)

                # Check mathematical and format predictions outside measurement.
                rows = {row["method"]: row for row in report["results"]}
                B, n = X.shape
                expected_raw = HEADER_BYTES + (X.size + 7) // 8
                expected_reference = expected_raw + (n + 7) // 8

                if rows["raw"]["archive_bytes"] != expected_raw:
                    raise RuntimeError("Unexpected raw archive length.")

                for method in REFERENCE_METHODS:
                    if rows[method]["archive_bytes"] != expected_reference:
                        raise RuntimeError(
                            f"Unexpected reference archive length: {method}"
                        )

                counts = X.sum(axis=0, dtype=np.uint64)
                minimum_J = int(np.minimum(counts, B - counts).sum())

                if rows["majority"]["hamming_cost"] != minimum_J:
                    raise RuntimeError("The majority cost is not minimal.")

                if encode(X, "first", **codec_options) != encode(
                    X, "best_observed", **codec_options
                ):
                    raise RuntimeError("The earliest observed tie was not kept.")

                if report["decoder_package"] != package:
                    raise RuntimeError("The decoder package changed during the run.")

                report["input"] = {
                    "path": input_path.relative_to(run_directory).as_posix(),
                    "bytes": len(input_bytes),
                    "sha256": sha256(input_bytes).hexdigest(),
                }

                report_path = save_report(
                    report, run_directory / "batches"
                )

                # Count only successfully saved reports.
                manifest["reports"].append(
                    report_path.relative_to(run_directory).as_posix()
                )
                manifest["completed_batches"] += 1
                manifest["method_results"] += len(report["results"])
                manifest["timing_records"] += len(report["timings"])
                write_json(manifest_path, manifest)

            print(
                f"p={k / config['p_denominator']:.2f}: "
                f"{manifest['completed_batches']}/"
                f"{manifest['expected_batches']} batches saved",
                flush=True,
            )

        for relative, expected_hash in fingerprints.items():
            actual_hash = sha256((PROJECT / relative).read_bytes()).hexdigest()
            if actual_hash != expected_hash:
                raise RuntimeError(f"Source changed during the run: {relative}")

    except (Exception, KeyboardInterrupt) as error:
        manifest["status"] = "failed"
        manifest["error"] = f"{type(error).__name__}: {error}"
        write_json(manifest_path, manifest)
        raise

    manifest["status"] = "complete"
    manifest["current_batch"] = None
    write_json(manifest_path, manifest)
    return run_directory


if __name__ == "__main__":
    config = json.loads(
        (PROJECT / "experiment" / "phase1-pilot.json").read_text(
            encoding="utf-8"
        )
    )
    directory = run_pilot(config)
    manifest = json.loads(
        (directory / "manifest.json").read_text(encoding="utf-8")
    )

    print("Status:", manifest["status"])
    print("Batches:", manifest["completed_batches"])
    print("Method results:", manifest["method_results"])
    print("Timing records:", manifest["timing_records"])
    print("Saved pilot:", directory)