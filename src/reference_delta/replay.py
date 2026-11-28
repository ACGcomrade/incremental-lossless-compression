"""Reproduce saved deterministic data and codec results without new measurements.

Run ``python -m reference_delta.replay RUN_DIRECTORY [--output NEW_JSON]``.
The optional output must be a new file outside the saved run directory.
"""

import argparse
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import platform
import sys
from time import get_clock_info
import zlib

import numpy as np

from reference_delta.analysis import load_run
from reference_delta.codecs import (
    ALL_REFERENCE_METHODS, decode, encode, extract_reference, hamming_cost,
)
from reference_delta.data import generate_batch


class ReplayVerificationError(ValueError):
    """A failed replay, with its partial verification report in ``report``."""

    def __init__(self, message, report):
        super().__init__(message)
        self.report = report


def _current_environment():
    return {
        "python": platform.python_version(), "numpy": np.__version__,
        "zlib": zlib.ZLIB_RUNTIME_VERSION, "platform": platform.platform(),
        "timer_resolution_seconds": get_clock_info("perf_counter").resolution,
        "generator_numpy": np.__version__, "bit_generator": "PCG64",
    }


def _environment_comparisons(reports, current):
    """Group runtime records without conflating their per-batch timestamps."""
    groups = Counter()
    for report in reports:
        runtime = report.get("runtime", {})
        values = {field: runtime.get(field) for field in current
                  if field not in ("generator_numpy", "bit_generator")}
        values["generator_numpy"] = report["metadata"].get("numpy_version")
        values["bit_generator"] = report["metadata"].get("bit_generator")
        groups[json.dumps(values, sort_keys=True)] += 1
    result = []
    for serialized, count in groups.items():
        recorded = json.loads(serialized)
        result.append({
            "batches": count, "recorded": recorded,
            "comparison": {
                field: ("not_recorded" if value is None else
                        "match" if value == current[field] else "different")
                for field, value in recorded.items()
            },
        })
    return result


def _missing_fingerprints(manifest, reports):
    missing = []
    if "config_sha256" not in manifest:
        missing.append({"kind": "config_sha256", "files": ["config.json"]})
    if "schedule_file" not in manifest:
        missing.append({"kind": "schedule", "files": []})
    elif "schedule_sha256" not in manifest:
        missing.append({"kind": "schedule_sha256", "files": [manifest["schedule_file"]]})
    if "report_sha256" not in manifest:
        missing.append({"kind": "report_sha256", "files": list(manifest["reports"])})
    for relative, report in zip(manifest["reports"], reports, strict=True):
        methods = [row["method"] for row in report["results"] if "archive_sha256" not in row]
        if methods:
            missing.append({"kind": "archive_sha256", "report": relative, "methods": methods})
    return missing


def replay_run(run_directory):
    """Load/audit a saved run, regenerate each batch, and rerun its codecs.

    Return a JSON-serializable report, or raise ReplayVerificationError with a
    partial report. Counts record successful checks only. Missing historical
    archive hashes do not block size, cost, or recovery checks, but leave
    historical encoded-byte identity unverified. No timing or allocation
    measurements are taken and no files are written.
    """
    root = Path(run_directory).resolve()
    current = _current_environment()
    checks = dict.fromkeys((
        "batches_regenerated", "input_bytes_matches", "input_sha256_matches",
        "archive_size_matches", "hamming_cost_matches", "hamming_cost_not_applicable",
        "roundtrip_matches", "archive_sha256_matches", "methods_completed",
    ), 0)
    verification = {
        "verification_schema_version": 1, "status": "in_progress",
        "run_id": root.name, "run_directory": str(root),
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "scope": {
            "data_regeneration": "Saved configuration and per-batch seed identifiers.",
            "codec_replay": "Saved methods and zlib parameters; size, Hamming cost, and full recovery.",
            "historical_encoded_bytes": "Verified only where archive_sha256 was recorded; missing hashes are not_recorded.",
            "performance": "No timing or memory measurements; saved measurement consistency is checked by load_run only.",
            "environment": "Recorded/current versions are compared for context; successful content checks determine replay status.",
            "attachments": "Protocol documents and archived source attachments are not read or required.",
        },
        "current_environment": current, "checks": checks,
        "not_recorded": [],
    }
    context = {"check": "load_run"}

    def require(condition, name, message):
        context["check"] = name
        if not condition:
            raise ValueError(message)
        checks[name] += 1

    try:
        saved = load_run(root)
        manifest, config, reports = saved["manifest"], saved["config"], saved["reports"]
        verification["load_audit"] = saved["audit"]
        verification["not_recorded"] = _missing_fingerprints(manifest, reports)
        verification["recorded_environments"] = _environment_comparisons(reports, current)
        verification["expected"] = {
            "batches": len(reports), "method_results": len(saved["method_rows"]),
            "archive_hashes_recorded": sum("archive_sha256" in row for row in saved["method_rows"]),
        }
        context["check"] = "generator_configuration"
        if config["random"]["bit_generator"] != "PCG64":
            raise ValueError("Replay supports only the recorded PCG64 bit generator.")
        codec_options = {"zlib_level": config["zlib"]["level"],
                         "zlib_wbits": config["zlib"]["wbits"]}
        for relative, report in zip(manifest["reports"], reports, strict=True):
            metadata = report["metadata"]
            context = {"report": relative, "k": metadata["k"],
                       "batch_index": metadata["batch_index"], "check": "generate_batch"}
            batch = generate_batch(
                config["B"], config["n_bits"], metadata["k"], metadata["batch_index"],
                root_seed=config["random"]["root_seed"], stage_id=config["random"]["stage_id"],
                p_denominator=config["p_denominator"],
            )
            X = batch["X"]
            checks["batches_regenerated"] += 1
            context["check"] = "encode_raw_input"
            raw = encode(X, "raw", **codec_options)
            context["check"] = "read_saved_input"
            input_path = (root / report["input"]["path"]).resolve()
            if not input_path.is_relative_to(root):
                raise ValueError("Input path escapes saved run.")
            require(raw == input_path.read_bytes(), "input_bytes_matches",
                    "Regenerated input bytes differ from the saved input.")
            require(sha256(raw).hexdigest() == report["input"]["sha256"], "input_sha256_matches",
                    "Regenerated input SHA-256 differs from the recorded fingerprint.")
            rows = {row["method"]: row for row in report["results"]}
            for method in config["methods"]:
                context.update(method=method, check="encode")
                row = rows[method]
                archive = raw if method == "raw" else encode(X, method, **codec_options)
                require(len(archive) == row["archive_bytes"], "archive_size_matches",
                        "Replayed encoded archive size differs from the recorded size.")
                if method in ALL_REFERENCE_METHODS:
                    context["check"] = "extract_reference"
                    reference = extract_reference(archive, method, zlib_wbits=codec_options["zlib_wbits"])
                    require(hamming_cost(X, reference) == row["hamming_cost"], "hamming_cost_matches",
                            "Replayed Hamming cost differs from the recorded cost.")
                else:
                    require(row["hamming_cost"] is None, "hamming_cost_not_applicable",
                            "A method without a reference has a recorded Hamming cost.")
                context["check"] = "decode"
                restored = decode(archive, method, zlib_wbits=codec_options["zlib_wbits"])
                require(np.array_equal(restored, X), "roundtrip_matches",
                        "Replayed decode did not recover the complete input matrix.")
                if "archive_sha256" in row:
                    require(sha256(archive).hexdigest() == row["archive_sha256"], "archive_sha256_matches",
                            "Replayed encoded archive SHA-256 differs from the recorded fingerprint.")
                checks["methods_completed"] += 1
        verification["status"] = "passed"
    except (ValueError, OSError, KeyError, TypeError) as error:
        verification["status"] = "failed"
        verification["failure"] = {**context, "error": str(error), "type": type(error).__name__}
        verification["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
        raise ReplayVerificationError(str(error), verification) from error
    verification["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
    return verification


def _output_path(run_directory, output):
    root, path = Path(run_directory).resolve(), Path(output).resolve()
    if path.is_relative_to(root):
        raise ValueError("Verification output must be outside the saved run directory.")
    if path.exists():
        raise FileExistsError(f"Verification output already exists: {path}")
    return path


def main(argv=None):
    """CLI entry point; write only a new explicitly requested verification file."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_directory", type=Path)
    parser.add_argument("--output", type=Path, help="New JSON file outside the saved run directory.")
    args = parser.parse_args(argv)
    try:
        output = None if args.output is None else _output_path(args.run_directory, args.output)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    exit_code = 0
    try:
        report = replay_run(args.run_directory)
    except ReplayVerificationError as error:
        report, exit_code = error.report, 1
    serialized = json.dumps(report, indent=2, allow_nan=False) + "\n"
    if output is None:
        print(serialized, end="")
    else:
        try:
            # Resolve again after replay; a symlink must not redirect the output
            # into the run. Exclusive creation also rejects existing hardlinks.
            output = _output_path(args.run_directory, args.output)
            output.parent.mkdir(parents=True, exist_ok=True)
            with output.open("x", encoding="utf-8") as stream:
                stream.write(serialized)
        except (ValueError, OSError) as error:
            print(f"Cannot write verification report: {error}", file=sys.stderr)
            return 2
        print(f"{report['status']}: {output}")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
