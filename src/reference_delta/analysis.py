"""Read saved runs and summarize independent batches without rerunning codecs."""

from collections import Counter, defaultdict
from fractions import Fraction
from hashlib import sha256
import json
import math
from pathlib import Path
from statistics import mean, median, stdev

import numpy as np


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _file(root, relative):
    path = (root / relative).resolve()
    _require(path.is_relative_to(root.resolve()), f"Path escapes run: {relative}")
    return path


def _json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_run(run_directory, *, verify_files=True):
    """Audit one complete run, preserving batch identities in flattened rows.

    Hashes are checked against archived files, never against today's source.
    Legacy pilots need not have a schedule or protocol snapshot. Disabling file
    verification skips content hashes; it does not skip report consistency.
    """
    root = Path(run_directory).resolve()
    manifest = _json(root / "manifest.json")
    config_path = root / "config.json"
    config = _json(config_path)
    _require(manifest["status"] == "complete", "Run is not complete.")
    methods = config["methods"]
    indices = config["p_indices"]
    count = config["batches_per_p"]
    repeats = config["timing"]["repeats"]
    denominator = config["p_denominator"]
    _require(bool(methods) and len(set(methods)) == len(methods), "Duplicate/empty methods.")
    _require(bool(indices) and len(set(indices)) == len(indices), "Duplicate/empty p indices.")
    _require(count > 0 and repeats > 0 and denominator > 0, "Invalid run counts.")
    expected_keys = {(k, b) for k in indices for b in range(count)}
    expected_batches = len(expected_keys)
    expected_results = expected_batches * len(methods)
    expected_timings = expected_results * repeats
    for field, expected in (
        ("expected_batches", expected_batches),
        ("completed_batches", expected_batches),
        ("method_results", expected_results),
        ("timing_records", expected_timings),
    ):
        _require(manifest[field] == expected, f"Manifest {field} differs from configuration.")
    report_files = manifest["reports"]
    _require(len(report_files) == expected_batches, "Incorrect report count.")
    _require(len(set(report_files)) == len(report_files), "Duplicate report paths.")
    run_kind = config.get("run_kind", "pilot")
    if "run_kind" in manifest:
        _require(manifest["run_kind"] == run_kind, "Run kind differs from configuration.")
    if "config_sha256" in manifest and verify_files:
        _require(sha256(config_path.read_bytes()).hexdigest() == manifest["config_sha256"],
                 "Configuration hash mismatch.")

    schedule = None
    if "schedule_file" in manifest:
        schedule_path = _file(root, manifest["schedule_file"])
        schedule = _json(schedule_path)
        expected_order = config.get("batch_order", {"kind": "grouped_by_p"})
        _require(schedule["version"] == 1, "Unsupported schedule version.")
        _require(schedule["batch_order"] == manifest["batch_order"] == expected_order,
                 "Schedule ordering differs from configuration.")
        scheduled_keys = [(x["k"], x["batch_index"]) for x in schedule["batches"]]
        _require(Counter(scheduled_keys) == Counter({key: 1 for key in expected_keys}),
                 "Schedule batch coverage differs from configuration.")
        if verify_files:
            _require(sha256(schedule_path.read_bytes()).hexdigest() == manifest["schedule_sha256"],
                     "Schedule hash mismatch.")
    protocol = manifest.get("protocol")
    if protocol is not None:
        _require(protocol["source_path"] == config["protocol_file"],
                 "Protocol path differs from configuration.")
        if verify_files:
            _require(sha256(_file(root, protocol["path"]).read_bytes()).hexdigest() == protocol["sha256"],
                     "Protocol snapshot hash mismatch.")
    if run_kind == "confirmation":
        _require(schedule is not None and protocol is not None and "config_sha256" in manifest,
                 "Confirmation is missing its frozen configuration, protocol, or schedule.")

    package = manifest["decoder_package"]
    package_bytes = package["bytes"]
    _require(sum(x["bytes"] for x in package["files"]) == package_bytes,
             "Decoder package byte inventory differs.")
    _require(len({x["path"] for x in package["files"]}) == len(package["files"]),
             "Duplicate decoder package paths.")
    for item in package["files"]:
        source_key = "src/" + item["path"]
        _require(manifest["source_sha256"].get(source_key) == item["sha256"],
                 "Decoder inventory differs from source fingerprints.")
        if verify_files:
            content = _file(root / "source", source_key).read_bytes()
            _require(len(content) == item["bytes"], "Decoder snapshot byte count differs.")
    if verify_files:
        for relative, fingerprint in manifest["source_sha256"].items():
            content = _file(root / "source", relative).read_bytes()
            _require(sha256(content).hexdigest() == fingerprint,
                     f"Source snapshot hash mismatch: {relative}")

    reports, method_rows, timing_rows = [], [], []
    seen_keys = []
    random = config["random"]
    expected_timing_keys = Counter({(method, r): 1 for method in methods for r in range(repeats)})
    for sequence_index, relative in enumerate(report_files):
        report = _json(_file(root, relative))
        metadata = report["metadata"]
        key = (metadata["k"], metadata["batch_index"])
        seen_keys.append(key)
        _require(key in expected_keys, f"Unexpected batch identity: {key}")
        expected_metadata = {
            "B": config["B"], "n_bits": config["n_bits"],
            "p_denominator": denominator, "p": metadata["k"] / denominator,
            "root_seed": random["root_seed"], "stage_id": random["stage_id"],
            "bit_generator": random["bit_generator"],
        }
        for field, value in expected_metadata.items():
            _require(metadata[field] == value, f"Batch {key}: metadata {field} differs.")
        seed_prefix = [random["root_seed"], random["stage_id"], *key]
        _require(metadata["seed_key_u"] == seed_prefix + [0]
                 and metadata["seed_key_z"] == seed_prefix + [1], f"Batch {key}: seed keys differ.")
        if schedule is not None:
            _require(key == scheduled_keys[sequence_index], "Report order differs from schedule.")
            _require(report["execution"] == {
                "sequence_index": sequence_index, "run_kind": run_kind,
                "batch_order_kind": manifest["batch_order"]["kind"],
            }, "Report execution identity differs from schedule.")
        _require(report["codec_settings"] == {
            "methods": methods, "zlib_level": config["zlib"]["level"],
            "zlib_wbits": config["zlib"]["wbits"],
        }, f"Batch {key}: codec settings differ.")
        _require(report["timing_settings"] == config["timing"], f"Batch {key}: timing settings differ.")
        _require(report["decoder_package"] == package, f"Batch {key}: decoder package differs.")
        _require(report["memory_measurement"]["calls_per_direction_per_method"] == 1,
                 f"Batch {key}: unexpected memory repetition count.")
        _require(Counter(row["method"] for row in report["results"]) == Counter(methods),
                 f"Batch {key}: method coverage differs.")
        timings = report["timings"]
        _require(Counter((x["method"], x["repeat"]) for x in timings) == expected_timing_keys,
                 f"Batch {key}: timing coverage differs.")
        for r in range(repeats):
            ordered = sorted((x for x in timings if x["repeat"] == r),
                             key=lambda x: x["order_position"])
            _require([x["order_position"] for x in ordered] == list(range(len(methods))),
                     f"Batch {key}: timing positions differ.")
            if config["timing"]["method_order"] == "rotate_per_repeat":
                shift = r % len(methods)
                _require([x["method"] for x in ordered] == methods[shift:] + methods[:shift],
                         f"Batch {key}: timing rotation differs.")
        input_record = report["input"]
        raw_bytes = 8 + (config["B"] * config["n_bits"] + 7) // 8
        _require(input_record["bytes"] == report["raw_archive_bytes"] == raw_bytes,
                 f"Batch {key}: raw input size differs.")
        if verify_files:
            content = _file(root, input_record["path"]).read_bytes()
            _require(len(content) == input_record["bytes"]
                     and sha256(content).hexdigest() == input_record["sha256"],
                     f"Batch {key}: input hash or length mismatch.")
        identity = {"run_id": root.name, "report_file": relative, "k": key[0],
                    "p": metadata["p"], "p_denominator": denominator, "batch_index": key[1]}
        for row in report["results"]:
            _require(row["roundtrip_ok"] is True, f"Batch {key}: recovery did not pass.")
            _require(row["archive_bytes"] > 0
                     and row["archive_ratio"] == row["archive_bytes"] / raw_bytes,
                     f"Batch {key}: archive accounting differs.")
            _require(row["decoder_package_bytes"] == package_bytes
                     and row["packaging_bytes"] == 0
                     and row["total_delivery_bytes"] == row["archive_bytes"] + package_bytes,
                     f"Batch {key}: delivery accounting differs.")
            samples = [x for x in timings if x["method"] == row["method"]]
            for direction in ("encode", "decode"):
                values = [x[direction + "_ns"] for x in samples]
                _require(all(math.isfinite(v) and v >= 0 for v in values), "Invalid timing value.")
                _require(row[direction + "_median_ns"] == median(values),
                         f"Batch {key}: saved timing median differs.")
                payload = (config["B"] * config["n_bits"] if direction == "encode"
                           else row["archive_bytes"])
                peak = row[direction + "_peak_traced_bytes"]
                _require(peak >= 0 and row[direction + "_input_payload_bytes"] == payload
                         and row[direction + "_input_plus_traced_peak_bytes"] == payload + peak,
                         f"Batch {key}: memory accounting differs.")
            _require(not identity.keys() & row.keys(), "Result collides with batch identity fields.")
            method_rows.append({**identity, **row})
        for row in timings:
            _require(not identity.keys() & row.keys(), "Timing collides with batch identity fields.")
            timing_rows.append({**identity, **row})
        reports.append(report)
    _require(Counter(seen_keys) == Counter({key: 1 for key in expected_keys}),
             "Batch coverage is incomplete or duplicated.")
    return {"manifest": manifest, "config": config, "reports": reports,
            "method_rows": method_rows, "timing_rows": timing_rows,
            "audit": {"batches": len(reports), "method_results": len(method_rows),
                      "timing_records": len(timing_rows), "recovery_checks": len(method_rows),
                      "files_verified": bool(verify_files), "run_kind": run_kind}}


def summary_by_p(method_rows):
    """Summarize batches, keeping rational p identities across denominator changes."""
    groups = defaultdict(list)
    for row in method_rows:
        p = Fraction(row["k"], row["p_denominator"])
        groups[(p, row["method"])].append(row)
    result = {}
    metrics = {
        "size": ("archive_bytes", 1), "encode": ("encode_median_ns", 1000),
        "decode": ("decode_median_ns", 1000),
        "encode_memory": ("encode_input_plus_traced_peak_bytes", 1024),
        "decode_memory": ("decode_input_plus_traced_peak_bytes", 1024),
    }
    for key, rows in groups.items():
        _require(len(rows) >= 2, "Sample SD requires at least two batches per group.")
        identities = {(r["run_id"], r["k"], r["p_denominator"], r["batch_index"]) for r in rows}
        _require(len(identities) == len(rows), "Duplicate batch in summary group.")
        _require(len({r["run_id"] for r in rows}) == 1, "Summarize different runs separately.")
        item = {"p": float(key[0]), "n_batches": len(rows)}
        for name, (field, divisor) in metrics.items():
            values = [r[field] / divisor for r in rows]
            suffix = "_kib" if name.endswith("memory") else ("_us" if name in ("encode", "decode") else "")
            item[name + "_mean" + suffix] = mean(values)
            item[name + "_sd" + suffix] = stdev(values)
        costs = [r["hamming_cost"] for r in rows]
        _require(all(v is None for v in costs) or all(v is not None for v in costs),
                 "Mixed applicable and inapplicable Hamming costs.")
        item["J_mean"] = None if costs[0] is None else mean(costs)
        item["J_sd"] = None if costs[0] is None else stdev(costs)
        result[key] = item
    return result


def bootstrap_mean_ci(values, *, seed, resamples=10000):
    """Pointwise percentile 95% interval for a mean; pass paired differences.

    One value must represent one independent batch, not one timing repetition.
    These intervals are not simultaneous or multiplicity-adjusted intervals.
    """
    values = np.asarray(values, dtype=float)
    _require(values.ndim == 1 and values.size > 0 and np.all(np.isfinite(values)),
             "Bootstrap values must be a finite nonempty one-dimensional sequence.")
    _require(isinstance(resamples, int) and resamples >= 2, "Use at least two bootstrap resamples.")
    rng = np.random.Generator(np.random.PCG64(np.random.SeedSequence(seed)))
    indices = rng.integers(0, len(values), size=(resamples, len(values)))
    means = values[indices].mean(axis=1)
    lower, upper = np.quantile(means, [0.025, 0.975], method="linear")
    return float(lower), float(upper)


def block_entropy_bits(p, B, n):
    """Shannon entropy of X under the shared Bernoulli-flip column model."""
    p = float(p)
    _require(math.isfinite(p) and 0 <= p <= 1, "p must be between zero and one.")
    _require(isinstance(B, int) and isinstance(n, int) and B >= 1 and n >= 1,
             "B and n must be positive integers.")
    if p in (0.0, 1.0) or B == 1:
        return float(n)
    if p == 0.5:
        return float(B * n)
    terms = []
    for w in range(B + 1):
        a = w * math.log(p) + (B - w) * math.log1p(-p)
        b = (B - w) * math.log(p) + w * math.log1p(-p)
        # q is one specific column pattern's probability; the binomial factor
        # accounts for all patterns with w ones. Logs avoid underflow in q.
        log_q = max(a, b) + math.log1p(math.exp(-abs(a - b))) - math.log(2)
        log_count = math.lgamma(B + 1) - math.lgamma(w + 1) - math.lgamma(B - w + 1)
        mass = math.exp(log_count + log_q)
        terms.append(-mass * log_q / math.log(2))
    return n * math.fsum(terms)
