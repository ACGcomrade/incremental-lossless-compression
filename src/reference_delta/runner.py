"""Run paired comparisons on one generated batch."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from statistics import median
from time import perf_counter_ns, get_clock_info
from reference_delta.measurements import add_resource_metrics

import platform
import zlib

import json

import numpy as np

from reference_delta.codecs import (
    METHODS,
    ALL_REFERENCE_METHODS,
    HEADER_BYTES,
    encode,
    decode,
    extract_reference,
    hamming_cost,
)
from reference_delta.data import generate_batch


def run_batch(
    batch,
    *,
    methods=METHODS,
    zlib_level=6,
    zlib_wbits=15,
):
    X = batch["X"]
    methods = list(methods)

    raw_archive_bytes = HEADER_BYTES + (X.size + 7) // 8
    results = []

    for method in methods:
        A = encode(
            X,
            method,
            zlib_level=zlib_level,
            zlib_wbits=zlib_wbits,
        )

        recovered = decode(A, method, zlib_wbits=zlib_wbits)
        roundtrip_ok = np.array_equal(recovered, X)

        if not roundtrip_ok:
            raise RuntimeError(f"Recovery failed for method: {method}")

        J = None
        if method in ALL_REFERENCE_METHODS:
            reference = extract_reference(A, method, zlib_wbits=zlib_wbits)
            J = hamming_cost(X, reference)

        results.append(
            {
                "method": method,
                "archive_bytes": len(A),
                "archive_sha256": sha256(A).hexdigest(),
                "archive_ratio": len(A) / raw_archive_bytes,
                "hamming_cost": J,
                "roundtrip_ok": bool(roundtrip_ok),
            }
        )

    return {
        "metadata": batch["metadata"].copy(),
        "codec_settings": {
            "methods": methods,
            "zlib_level": zlib_level,
            "zlib_wbits": zlib_wbits,
        },
        "raw_archive_bytes": raw_archive_bytes,
        "results": results,
    }

def measure_batch(
    batch,
    *,
    methods=METHODS,
    zlib_level=6,
    zlib_wbits=15,
    warmup_runs=1,
    repeats=5,
):
    methods = list(methods)

    if not methods or len(methods) != len(set(methods)):
        raise ValueError("Methods must be nonempty and unique.")
    if warmup_runs < 0 or repeats < 1:
        raise ValueError("Warmups must be nonnegative; repeats must be positive.")

    # Establish correctness, sizes, and archive hashes outside timed intervals.
    report = run_batch(
        batch,
        methods=methods,
        zlib_level=zlib_level,
        zlib_wbits=zlib_wbits,
    )
    X = batch["X"]
    expected_sizes = {
        row["method"]: row["archive_bytes"]
        for row in report["results"]
    }

    # Warm up each complete encoder and decoder.
    for _ in range(warmup_runs):
        for method in methods:
            A = encode(
                X, method,
                zlib_level=zlib_level,
                zlib_wbits=zlib_wbits,
            )
            recovered = decode(A, method, zlib_wbits=zlib_wbits)

            if not np.array_equal(recovered, X):
                raise RuntimeError(f"Warmup recovery failed: {method}")

            del A, recovered

    timings = []

    # Rotate method order for each measured repetition.
    for repeat in range(repeats):
        shift = repeat % len(methods)
        order = methods[shift:] + methods[:shift]

        for position, method in enumerate(order):
            start = perf_counter_ns()
            A = encode(
                X, method,
                zlib_level=zlib_level,
                zlib_wbits=zlib_wbits,
            )
            encode_ns = perf_counter_ns() - start

            start = perf_counter_ns()
            recovered = decode(A, method, zlib_wbits=zlib_wbits)
            decode_ns = perf_counter_ns() - start

            # Validate only after both timing intervals have ended.
            if not np.array_equal(recovered, X):
                raise RuntimeError(f"Measured recovery failed: {method}")
            if len(A) != expected_sizes[method]:
                raise RuntimeError(f"Archive size changed: {method}")

            timings.append(
                {
                    "repeat": repeat,
                    "order_position": position,
                    "method": method,
                    "encode_ns": encode_ns,
                    "decode_ns": decode_ns,
                }
            )
            del A, recovered

    for row in report["results"]:
        samples = [
            sample for sample in timings
            if sample["method"] == row["method"]
        ]
        row["encode_median_ns"] = median(
            sample["encode_ns"] for sample in samples
        )
        row["decode_median_ns"] = median(
            sample["decode_ns"] for sample in samples
        )

    report["timing_settings"] = {
        "warmup_runs": warmup_runs,
        "repeats": repeats,
        "clock": "perf_counter_ns",
        "summary": "median",
        "method_order": "rotate_per_repeat",
    }
    report["timings"] = timings
    report["runtime"] = {
        "python": platform.python_version(),
        "numpy": np.__version__,
        "zlib": zlib.ZLIB_RUNTIME_VERSION,
        "platform": platform.platform(),
        "timer_resolution_seconds": get_clock_info("perf_counter").resolution,
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
    }

    return report

def save_report(report, directory="experiment/results/single-batch"):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)

    metadata = report["metadata"]
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    filename = (
        f"stage{metadata['stage_id']}_"
        f"k{metadata['k']}_"
        f"batch{metadata['batch_index']}_"
        f"{timestamp}.json"
    )
    path = directory / filename

    with path.open("x", encoding="utf-8") as file:
        json.dump(report, file, indent=2, allow_nan=False)
        file.write("\n")

    return path

def main(argv=None):
    project = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config", type=Path,
        default=project / "experiment" / "phase1-pilot.json",
        help="Run configuration; defaults to the five-method raw-difference pilot.",
    )
    parser.add_argument(
        "--output-root", type=Path,
        default=project / "experiment" / "results" / "single-batch",
        help="Directory for the single-batch JSON report.",
    )
    args = parser.parse_args(argv)

    with args.config.open(encoding="utf-8") as file:
        config = json.load(file)

    batch = generate_batch(
        config["B"],
        config["n_bits"],
        k=2,
        batch_index=0,
        root_seed=config["random"]["root_seed"],
        stage_id=config["random"]["stage_id"],
        p_denominator=config["p_denominator"],
    )

    report = measure_batch(
        batch,
        methods=config["methods"],
        zlib_level=config["zlib"]["level"],
        zlib_wbits=config["zlib"]["wbits"],
        warmup_runs=config["timing"]["warmup_runs"],
        repeats=config["timing"]["repeats"],
    )

    report = add_resource_metrics(report, batch)

    print("p:", report["metadata"]["p"])
    print("batch_index:", report["metadata"]["batch_index"])
    print(
        "method", "bytes", "J", "encode_us", "decode_us",
        sep="\t",
    )

    for row in report["results"]:
        print(
            row["method"],
            row["archive_bytes"],
            row["hamming_cost"],
            round(row["encode_median_ns"] / 1000, 3),
            round(row["decode_median_ns"] / 1000, 3),
            sep="\t",
        )

    print("Decoder package bytes:", report["decoder_package"]["bytes"])
    print(
        "method", "E_input+peak_B", "D_input+peak_B", "delivery_B",
        sep="\t",
    )

    for row in report["results"]:
        print(
            row["method"],
            row["encode_input_plus_traced_peak_bytes"],
            row["decode_input_plus_traced_peak_bytes"],
            row["total_delivery_bytes"],
            sep="\t",
        )

    saved_path = save_report(report, args.output_root)

    with saved_path.open(encoding="utf-8") as file:
        loaded_report = json.load(file)

    print("Timing records:", len(report["timings"]))
    print("Saved report:", saved_path.resolve())
    print("Saved report matches:", loaded_report == report)


if __name__ == "__main__":
    main()
