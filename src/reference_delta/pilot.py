"""Run and preserve Phase 1 pilots and a declared confirmation protocol."""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from reference_delta.codecs import (
    HEADER_BYTES,
    METHODS,
    ALL_METHODS,
    ALL_REFERENCE_METHODS,
    REFERENCE_METHODS,
    ZLIB_REFERENCE_METHODS,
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


def _json_bytes(value):
    return (json.dumps(value, indent=2, allow_nan=False) + "\n").encode("utf-8")


def write_json(path, value):
    """Replace a JSON file only after its new contents are written."""
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(_json_bytes(value))
    temporary.replace(path)


def _source_paths():
    paths = sorted((PROJECT / "src" / "reference_delta").glob("*.py"))
    paths += [
        PROJECT / "pyproject.toml",
        PROJECT / "uv.lock",
        PROJECT / ".python-version",
    ]
    return paths


def snapshot_sources(run_directory):
    """Preserve source files and record their SHA-256 fingerprints."""

    fingerprints = {}

    for path in _source_paths():
        relative = path.relative_to(PROJECT)
        content = path.read_bytes()
        destination = run_directory / "source" / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)
        fingerprints[relative.as_posix()] = sha256(content).hexdigest()

    return fingerprints


def _batch_order(config):
    order = config.get("batch_order", {"kind": "grouped_by_p"})
    if not isinstance(order, dict):
        raise ValueError("batch_order must be an object.")
    kind = order.get("kind")
    if kind == "grouped_by_p":
        if set(order) != {"kind"}:
            raise ValueError("grouped_by_p accepts only its kind field.")
    elif kind == "shuffled_p_blocks":
        if set(order) != {"kind", "seed"}:
            raise ValueError("shuffled_p_blocks requires kind and seed.")
        if type(order["seed"]) is not int or order["seed"] < 0:
            raise ValueError("The batch-order seed must be a nonnegative integer.")
    else:
        raise ValueError(f"Unsupported batch order: {kind!r}.")
    return order.copy()


def build_batch_schedule(config):
    """Return explicit (k, batch_index) records without generating any inputs.

    The schedule's PCG64 stream uses only batch_order.seed. Data generation
    keeps its existing root/stage/k/batch/component seed keys independently.
    """
    indices = config["p_indices"]
    denominator = config["p_denominator"]
    count = config["batches_per_p"]
    if (
        not isinstance(indices, list) or not indices
        or any(type(k) is not int for k in indices)
        or len(indices) != len(set(indices))
        or type(denominator) is not int or denominator <= 0
        or any(k < 0 or 2 * k > denominator for k in indices)
        or type(count) is not int or count < 1
    ):
        raise ValueError("Use unique valid p indices and a positive integer batch count.")
    order = _batch_order(config)
    if order["kind"] == "grouped_by_p":
        return [
            {"k": k, "batch_index": batch_index}
            for k in indices for batch_index in range(count)
        ]
    rng = np.random.Generator(np.random.PCG64(order["seed"]))
    return [
        {"k": int(k), "batch_index": batch_index}
        for batch_index in range(count)
        for k in rng.permutation(indices)
    ]


def _read_protocol(config, run_kind):
    relative = config.get("protocol_file")
    if relative is None:
        if run_kind == "confirmation":
            raise ValueError("Confirmation requires a declared protocol_file.")
        return None
    if not isinstance(relative, str) or not relative or Path(relative).is_absolute():
        raise ValueError("protocol_file must be a project-relative file path.")
    path = (PROJECT / relative).resolve()
    if not path.is_relative_to(PROJECT.resolve()) or not path.is_file():
        raise ValueError("protocol_file must resolve to an existing file inside the project.")
    content = path.read_bytes()
    if not content.strip():
        raise ValueError("The declared protocol must not be empty.")
    return path, path.relative_to(PROJECT.resolve()).as_posix(), content


def _verify_file(path, expected_hash, description):
    if not path.is_file() or sha256(path.read_bytes()).hexdigest() != expected_hash:
        raise RuntimeError(f"{description} changed during the run.")


def run_pilot(config, output_root=None, *, config_file=None):
    """Run either supported kind; the legacy name and default pilot remain valid.

    A private configuration copy drives execution. CLI calls also retain the
    original configuration bytes and check that file again before completion.
    """
    supplied_config = config
    supplied_config_bytes = _json_bytes(config)
    config = json.loads(supplied_config_bytes)
    run_kind = config.get("run_kind", "pilot")
    if run_kind not in ("pilot", "confirmation"):
        raise ValueError(f"Unsupported run kind: {run_kind!r}.")
    methods = config["methods"]
    timing = config["timing"]
    random = config["random"]

    if (
        len(methods) != len(set(methods))
        or set(methods) not in (set(METHODS), set(ALL_METHODS))
    ):
        raise ValueError(
            "The pilot requires each of the five baseline methods or all "
            "eight comparison methods exactly once."
        )
    if run_kind == "confirmation" and set(methods) != set(ALL_METHODS):
        raise ValueError("Confirmation requires all eight comparison methods.")

    if random["bit_generator"] != "PCG64":
        raise ValueError("The implemented generator is PCG64.")

    expected_timing = {
        "clock": "perf_counter_ns",
        "summary": "median",
        "method_order": "rotate_per_repeat",
    }
    if any(timing[key] != value for key, value in expected_timing.items()):
        raise ValueError("The timing configuration is not supported.")
    for key, minimum in (("warmup_runs", 0), ("repeats", 1)):
        if type(timing[key]) is not int or timing[key] < minimum:
            raise ValueError(f"Invalid timing {key}.")
    for key in ("B", "n_bits"):
        if type(config[key]) is not int or not 1 <= config[key] <= 2**32 - 1:
            raise ValueError(f"Invalid input dimension: {key}.")
    for key in ("root_seed", "stage_id"):
        if type(random[key]) is not int or random[key] < 0:
            raise ValueError(f"Invalid input seed identifier: {key}.")

    order = _batch_order(config)
    if run_kind == "confirmation" and order["kind"] != "shuffled_p_blocks":
        raise ValueError("Confirmation requires shuffled_p_blocks batch order.")
    schedule = build_batch_schedule(config)
    protocol = _read_protocol(config, run_kind)
    config_path = None if config_file is None else Path(config_file).resolve()
    config_bytes = supplied_config_bytes if config_path is None else config_path.read_bytes()
    if json.loads(config_bytes) != config:
        raise ValueError("config_file contents differ from the supplied configuration.")

    if output_root is None:
        output_root = PROJECT / "experiment" / "results" / run_kind

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    run_directory = Path(output_root).resolve() / timestamp
    run_directory.mkdir(parents=True, exist_ok=False)
    (run_directory / "inputs").mkdir()

    (run_directory / "config.json").write_bytes(config_bytes)
    config_hash = sha256(config_bytes).hexdigest()
    schedule_record = {
        "version": 1,
        "batch_order": order,
        "bit_generator": "PCG64" if order["kind"] == "shuffled_p_blocks" else None,
        "batches": schedule,
    }
    write_json(run_directory / "schedule.json", schedule_record)
    schedule_hash = sha256((run_directory / "schedule.json").read_bytes()).hexdigest()
    protocol_record = None
    if protocol is not None:
        protocol_path, protocol_relative, protocol_bytes = protocol
        destination = run_directory / "protocol" / protocol_path.name
        destination.parent.mkdir()
        destination.write_bytes(protocol_bytes)
        protocol_record = {
            "source_path": protocol_relative,
            "path": destination.relative_to(run_directory).as_posix(),
            "sha256": sha256(protocol_bytes).hexdigest(),
        }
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
        "run_kind": run_kind,
        "batch_order": order,
        "config_sha256": config_hash,
        "schedule_file": "schedule.json",
        "schedule_sha256": schedule_hash,
        "protocol": protocol_record,
        "prepared_at_utc": datetime.now(timezone.utc).isoformat(),
        "expected_batches": len(schedule),
        "completed_batches": 0,
        "method_results": 0,
        "timing_records": 0,
        "current_batch": None,
        "current_schedule_index": None,
        "reports": [],
        "source_sha256": fingerprints,
        "decoder_package": package,
    }
    manifest_path = run_directory / "manifest.json"
    write_json(manifest_path, manifest)

    try:
        for sequence_index, entry in enumerate(schedule):
            k = entry["k"]
            batch_index = entry["batch_index"]
            label = (
                f"stage{random['stage_id']}_"
                f"k{k}_batch{batch_index}"
            )
            manifest["current_batch"] = label
            manifest["current_schedule_index"] = sequence_index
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

            # All methods receive this same input; scheduling does not alter
            # its root/stage/k/batch/component seed identifiers.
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

            # Only the original raw-difference formats have fixed lengths.
            # Compressed-difference lengths may depend on the reference.
            for method in REFERENCE_METHODS:
                if rows[method]["archive_bytes"] != expected_reference:
                    raise RuntimeError(
                        f"Unexpected reference archive length: {method}"
                    )

            counts = X.sum(axis=0, dtype=np.uint64)
            minimum_J = int(np.minimum(counts, B - counts).sum())

            if rows["majority"]["hamming_cost"] != minimum_J:
                raise RuntimeError("The majority cost is not minimal.")

            # Raw differences make every observed candidate tie. This
            # equality must not be imposed on compressed differences.
            if encode(X, "first", **codec_options) != encode(
                X, "best_observed", **codec_options
            ):
                raise RuntimeError("The earliest observed tie was not kept.")

            if all(method in rows for method in ZLIB_REFERENCE_METHODS):
                if rows["majority_zlib"]["hamming_cost"] != minimum_J:
                    raise RuntimeError("The compressed majority cost is not minimal.")
                if rows["first_zlib"]["hamming_cost"] != rows["first"]["hamming_cost"]:
                    raise RuntimeError("The first-reference costs differ across formats.")
                if any(
                    rows[method]["hamming_cost"] < minimum_J
                    for method in ALL_REFERENCE_METHODS
                ):
                    raise RuntimeError("A reference cost is below the majority minimum.")
                # The first row is one candidate in the observed search;
                # majority need not be an observed row or minimize bytes.
                if (
                    rows["best_observed_zlib"]["archive_bytes"]
                    > rows["first_zlib"]["archive_bytes"]
                ):
                    raise RuntimeError(
                        "Compressed observed search missed the first candidate."
                    )

            if report["decoder_package"] != package:
                raise RuntimeError("The decoder package changed during the run.")

            report["execution"] = {
                "sequence_index": sequence_index,
                "run_kind": run_kind,
                "batch_order_kind": order["kind"],
            }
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

            block_end = (sequence_index + 1) % len(config["p_indices"]) == 0
            group_end = (
                sequence_index + 1 == len(schedule)
                or schedule[sequence_index + 1]["k"] != k
            )
            if (order["kind"] == "shuffled_p_blocks" and block_end) or (
                order["kind"] == "grouped_by_p" and group_end
            ):
                label = (
                    f"block={batch_index + 1}/{config['batches_per_p']}"
                    if order["kind"] == "shuffled_p_blocks"
                    else f"p={k / config['p_denominator']:.2f}"
                )
                print(
                    f"{label}: {manifest['completed_batches']}/"
                    f"{manifest['expected_batches']} batches saved",
                    flush=True,
                )

        if {path.relative_to(PROJECT).as_posix() for path in _source_paths()} != set(fingerprints):
            raise RuntimeError("The source-file inventory changed during the run.")
        for relative, expected_hash in fingerprints.items():
            _verify_file(PROJECT / relative, expected_hash, f"Source {relative}")
            _verify_file(
                run_directory / "source" / relative, expected_hash,
                f"Source snapshot {relative}",
            )
        if _json_bytes(supplied_config) != supplied_config_bytes:
            raise RuntimeError("The supplied configuration changed during the run.")
        _verify_file(run_directory / "config.json", config_hash, "Configuration snapshot")
        if config_path is not None:
            _verify_file(config_path, config_hash, "Configuration file")
        _verify_file(run_directory / "schedule.json", schedule_hash, "Schedule snapshot")
        if protocol_record is not None:
            _verify_file(protocol[0], protocol_record["sha256"], "Declared protocol")
            _verify_file(
                run_directory / protocol_record["path"], protocol_record["sha256"],
                "Protocol snapshot",
            )

    except (Exception, KeyboardInterrupt) as error:
        manifest["status"] = "failed"
        manifest["error"] = f"{type(error).__name__}: {error}"
        write_json(manifest_path, manifest)
        raise

    manifest["status"] = "complete"
    manifest["current_batch"] = None
    manifest["current_schedule_index"] = None
    write_json(manifest_path, manifest)
    return run_directory


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config", type=Path,
        default=PROJECT / "experiment" / "phase1-pilot.json",
        help="Run configuration; defaults to the five-method raw-difference pilot.",
    )
    parser.add_argument(
        "--output-root", type=Path,
        help="Parent directory; defaults to experiment/results/<run_kind>.",
    )
    args = parser.parse_args(argv)
    config = json.loads(args.config.read_text(encoding="utf-8"))
    directory = run_pilot(config, output_root=args.output_root, config_file=args.config)
    manifest = json.loads(
        (directory / "manifest.json").read_text(encoding="utf-8")
    )

    print("Run kind:", manifest["run_kind"])
    print("Status:", manifest["status"])
    print("Batches:", manifest["completed_batches"])
    print("Method results:", manifest["method_results"])
    print("Timing records:", manifest["timing_records"])
    print("Saved run:", directory)


if __name__ == "__main__":
    main()
