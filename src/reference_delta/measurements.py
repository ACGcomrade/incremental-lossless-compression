"""Independent allocation measurements and decoder delivery accounting."""

import gc
from hashlib import sha256
from pathlib import Path
import tracemalloc

import numpy as np

from reference_delta import codecs


def profile_call(function, *args, **kwargs):
    """Return the result and peak newly traced allocations, in bytes."""
    if tracemalloc.is_tracing():
        raise RuntimeError("A separate tracing session is already active.")

    gc.collect()
    tracemalloc.start()

    try:
        baseline, _ = tracemalloc.get_traced_memory()
        tracemalloc.reset_peak()

        result = function(*args, **kwargs)

        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    return result, max(0, peak - baseline)


def decoder_package_info():
    """Count the complete source files in the chosen delivery scheme."""
    package_directory = Path(codecs.__file__).resolve().parent
    files = []

    for name in ("__init__.py", "codecs.py"):
        content = (package_directory / name).read_bytes()
        files.append(
            {
                "path": f"reference_delta/{name}",
                "bytes": len(content),
                "sha256": sha256(content).hexdigest(),
            }
        )

    return {
        "bytes": sum(item["bytes"] for item in files),
        "files": files,
        "shared_runtime": [
            "Python",
            "NumPy",
            "Python standard library, including zlib",
        ],
        "pre_shared_protocol": "The decoder method is known.",
        "scope": "Complete delivered source files, not a minimal decoder.",
    }


def add_resource_metrics(report, batch):
    """Add untimed memory measurements and single-archive delivery costs."""
    if report["metadata"] != batch["metadata"]:
        raise ValueError("The report and batch identifiers do not match.")

    # Verify that this environment traces a known NumPy data allocation.
    probe, probe_peak = profile_call(
        np.empty, 1024 * 1024, dtype=np.uint8
    )
    probe_bytes = int(probe.nbytes)

    if probe_peak < probe_bytes:
        raise RuntimeError("The NumPy allocation probe was not fully traced.")

    del probe

    X = batch["X"]
    settings = report["codec_settings"]
    package = decoder_package_info()

    for row in report["results"]:
        method = row["method"]

        A, encode_peak = profile_call(
            codecs.encode,
            X,
            method,
            zlib_level=settings["zlib_level"],
            zlib_wbits=settings["zlib_wbits"],
        )

        recovered, decode_peak = profile_call(
            codecs.decode,
            A,
            method,
            zlib_wbits=settings["zlib_wbits"],
        )

        if not np.array_equal(recovered, X):
            raise RuntimeError(f"Memory-pass recovery failed: {method}")
        if len(A) != row["archive_bytes"]:
            raise RuntimeError(f"Memory-pass archive size changed: {method}")

        row.update(
            {
                "encode_input_payload_bytes": int(X.nbytes),
                "decode_input_payload_bytes": len(A),
                "encode_peak_traced_bytes": encode_peak,
                "decode_peak_traced_bytes": decode_peak,
                "encode_input_plus_traced_peak_bytes": int(X.nbytes) + encode_peak,
                "decode_input_plus_traced_peak_bytes": len(A) + decode_peak,
                "decoder_package_bytes": package["bytes"],
                "packaging_bytes": 0,
                "total_delivery_bytes": len(A) + package["bytes"],
            }
        )

        del A, recovered

    report["memory_measurement"] = {
        "tool": "tracemalloc",
        "unit": "bytes",
        "calls_per_direction_per_method": 1,
        "numpy_probe_payload_bytes": probe_bytes,
        "numpy_probe_peak_traced_bytes": probe_peak,
        "scope": (
            "Input payload plus peak newly traced allocations. "
            "Excludes preexisting object overhead and untracked native "
            "allocations; not RSS or exact theoretical M."
        ),
    }
    report["decoder_package"] = package
    report["delivery_scope"] = (
        "One archive plus one copy of the listed decoder source files, "
        "with the declared shared runtime and known method."
    )

    return report