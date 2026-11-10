import json
from pathlib import Path
import shutil
import subprocess
import sys
import tracemalloc

import numpy as np
import pytest

from reference_delta import codecs
from reference_delta.data import generate_batch
from reference_delta.measurements import (
    profile_call,
    decoder_package_info,
    add_resource_metrics,
)
from reference_delta.runner import measure_batch


def test_numpy_allocations_and_tracer_cleanup():
    array, peak = profile_call(np.empty, 1024 * 1024, dtype=np.uint8)

    assert array.nbytes == 1024 * 1024
    assert peak >= array.nbytes
    assert not tracemalloc.is_tracing()

    def fail():
        raise ValueError("Deliberate test failure")

    with pytest.raises(ValueError):
        profile_call(fail)

    assert not tracemalloc.is_tracing()


def test_decoder_package_is_sufficient(tmp_path):
    source = Path(codecs.__file__).resolve().parent
    destination = tmp_path / "reference_delta"
    destination.mkdir()

    expected_bytes = 0
    for name in ("__init__.py", "codecs.py"):
        shutil.copy2(source / name, destination / name)
        expected_bytes += (source / name).stat().st_size

    assert decoder_package_info()["bytes"] == expected_bytes

    X = np.array(
        [[1, 0, 1, 1, 0],
         [1, 0, 1, 1, 1],
         [0, 0, 1, 1, 0]],
        dtype=np.uint8,
    )
    archives = {
        method: codecs.encode(X, method).hex()
        for method in codecs.ALL_METHODS
    }

    script = """
import json
from pathlib import Path
import sys

sys.path.insert(0, sys.argv[1])
from reference_delta import codecs

expected_package = Path(sys.argv[1]).resolve() / "reference_delta"
assert Path(codecs.__file__).resolve().parent == expected_package

expected = [[1, 0, 1, 1, 0], [1, 0, 1, 1, 1], [0, 0, 1, 1, 0]]
for method, content in json.loads(sys.argv[2]).items():
    recovered = codecs.decode(bytes.fromhex(content), method)
    assert recovered.tolist() == expected
"""

    subprocess.run(
        [
            sys.executable, "-I", "-B", "-c", script,
            str(tmp_path), json.dumps(archives),
        ],
        cwd=tmp_path,
        check=True,
    )


def test_resource_metrics_preserve_timings_and_account_for_inputs():
    batch = generate_batch(3, 9, k=2, batch_index=0)
    report = measure_batch(
        batch, methods=codecs.ALL_METHODS, warmup_runs=0, repeats=1
    )
    original_timings = [sample.copy() for sample in report["timings"]]

    report = add_resource_metrics(report, batch)
    package_bytes = report["decoder_package"]["bytes"]

    assert report["timings"] == original_timings
    assert {row["method"] for row in report["results"]} == set(codecs.ALL_METHODS)

    for row in report["results"]:
        assert row["encode_input_payload_bytes"] == 27
        assert row["decode_input_payload_bytes"] == row["archive_bytes"]

        assert row["encode_input_plus_traced_peak_bytes"] == (
            27 + row["encode_peak_traced_bytes"]
        )
        assert row["decode_input_plus_traced_peak_bytes"] == (
            row["archive_bytes"] + row["decode_peak_traced_bytes"]
        )
        assert row["total_delivery_bytes"] == (
            row["archive_bytes"] + package_bytes
        )
        assert row["packaging_bytes"] == 0
