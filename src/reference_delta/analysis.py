"""Read saved runs and summarize independent batches without rerunning codecs."""

from collections import Counter, defaultdict
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import json
import math
from pathlib import Path
from statistics import mean, median, stdev

import numpy as np

from reference_delta.settings import validate_analysis_settings, validate_bootstrap_options


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _file(root, relative):
    path = (root / relative).resolve()
    _require(path.is_relative_to(root.resolve()), f"Path escapes run: {relative}")
    return path


def _json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _is_sha256(value):
    return (isinstance(value, str) and len(value) == 64
            and all(character in "0123456789abcdef" for character in value))


def _decoder_inventory(manifest):
    """Check recorded delivery accounting without opening source attachments."""
    package = manifest["decoder_package"]
    _require(sum(x["bytes"] for x in package["files"]) == package["bytes"],
             "Decoder package byte inventory differs.")
    _require(len({x["path"] for x in package["files"]}) == len(package["files"]),
             "Duplicate decoder package paths.")
    fingerprints = manifest.get("source_sha256", {})
    for item in package["files"]:
        source_key = "src/" + item["path"]
        if source_key in fingerprints:
            _require(fingerprints[source_key] == item["sha256"],
                     "Decoder inventory differs from source fingerprints.")
    return package


def verify_protocol_snapshot(run_directory):
    """Explicitly verify the recorded protocol attachment, not numerical data.

    This optional check requires the original snapshot bytes. It does not parse
    the document for experiment settings or certify the rest of the saved run.
    Missing metadata/files or a changed path/hash fail this check only.
    """
    root = Path(run_directory).resolve()
    manifest = _json(root / "manifest.json")
    config = _json(root / "config.json")
    protocol = manifest.get("protocol")
    _require(protocol is not None, "Run has no protocol snapshot metadata.")
    _require(protocol["source_path"] == config.get("protocol_file"),
             "Protocol path differs from configuration.")
    fingerprint = sha256(_file(root, protocol["path"]).read_bytes()).hexdigest()
    _require(fingerprint == protocol["sha256"], "Protocol snapshot hash mismatch.")
    return {"protocol_snapshot_verified": True, "path": protocol["path"],
            "sha256": fingerprint}


def verify_source_snapshots(run_directory):
    """Explicitly verify all recorded source attachments and decoder lengths.

    Only files listed in source_sha256 are source snapshots. This optional
    attachment check neither reruns the implementation nor verifies run data.
    """
    root = Path(run_directory).resolve()
    manifest = _json(root / "manifest.json")
    package = _decoder_inventory(manifest)
    fingerprints = manifest.get("source_sha256", {})
    _require(bool(fingerprints), "Run has no recorded source snapshots.")
    decoder_files = {"src/" + item["path"]: item for item in package["files"]}
    decoder_count = 0
    for relative, fingerprint in fingerprints.items():
        content = _file(root / "source", relative).read_bytes()
        _require(sha256(content).hexdigest() == fingerprint,
                 f"Source snapshot hash mismatch: {relative}")
        if relative in decoder_files:
            _require(len(content) == decoder_files[relative]["bytes"],
                     "Decoder snapshot byte count differs.")
            decoder_count += 1
    return {"source_snapshots_verified": True, "source_files": len(fingerprints),
            "decoder_files": decoder_count}


def load_run(run_directory, *, verify_files=True):
    """Audit analysis data, preserving batch identities in flattened rows.

    verify_files checks saved configuration/schedule hashes when recorded and
    input archive hashes and recorded report hashes. Report identities,
    coverage and numerical accounting are always checked. Version 2 runs must
    include report hashes and encoded-archive hashes; legacy omissions are
    reported explicitly. Encoded-archive hashes require replay to verify.
    Protocol documents and source attachments are never opened here;
    use their independent verify_* functions when those checks are wanted.

    audit.files_verified describes only analysis-data file hashes, with the
    exact categories in audit.verified_file_categories. It does not certify
    the whole archive. Disabling it does not skip report consistency checks.
    """
    root = Path(run_directory).resolve()
    manifest = _json(root / "manifest.json")
    config_path = root / "config.json"
    config = _json(config_path)
    validate_analysis_settings(config)
    schema_version = manifest.get("schema_version", 1)
    _require(type(schema_version) is int and schema_version in (1, 2),
             "Unsupported run schema_version.")
    if schema_version == 2:
        _require(all(key in manifest for key in
                     ("config_sha256", "schedule_file", "schedule_sha256", "report_sha256")),
                 "Version 2 run is missing required configuration, schedule or report hashes.")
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
    report_hashes = manifest.get("report_sha256")
    if "report_sha256" in manifest:
        _require(isinstance(report_hashes, dict) and set(report_hashes) == set(report_files),
                 "Report hash inventory differs from report paths.")
        _require(all(_is_sha256(value) for value in report_hashes.values()),
                 "Invalid report SHA-256 fingerprint.")
    run_kind = config.get("run_kind", "pilot")
    if "run_kind" in manifest:
        _require(manifest["run_kind"] == run_kind, "Run kind differs from configuration.")
    verified_categories = []
    if "config_sha256" in manifest and verify_files:
        _require(sha256(config_path.read_bytes()).hexdigest() == manifest["config_sha256"],
                 "Configuration hash mismatch.")
        verified_categories.append("configuration")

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
        if verify_files and "schedule_sha256" in manifest:
            _require(sha256(schedule_path.read_bytes()).hexdigest() == manifest["schedule_sha256"],
                     "Schedule hash mismatch.")
            verified_categories.append("schedule")
    if run_kind == "confirmation":
        _require(schedule is not None and "config_sha256" in manifest,
                 "Confirmation is missing its frozen configuration or schedule.")

    package = _decoder_inventory(manifest)
    package_bytes = package["bytes"]

    reports, method_rows, timing_rows = [], [], []
    archive_hashes_recorded = 0
    seen_keys = []
    random = config["random"]
    expected_timing_keys = Counter({(method, r): 1 for method in methods for r in range(repeats)})
    for sequence_index, relative in enumerate(report_files):
        report_bytes = _file(root, relative).read_bytes()
        if verify_files and report_hashes is not None:
            _require(sha256(report_bytes).hexdigest() == report_hashes[relative],
                     f"Report hash mismatch: {relative}")
        report = json.loads(report_bytes)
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
            if schema_version == 2 or "archive_sha256" in row:
                _require(_is_sha256(row.get("archive_sha256")),
                         f"Batch {key}: missing or invalid encoded archive SHA-256.")
                archive_hashes_recorded += 1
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
    if verify_files:
        if report_hashes is not None:
            verified_categories.append("batch_reports")
        verified_categories.append("input_archives")
    return {"manifest": manifest, "config": config, "reports": reports,
            "method_rows": method_rows, "timing_rows": timing_rows,
            "audit": {"batches": len(reports), "method_results": len(method_rows),
                      "timing_records": len(timing_rows), "recovery_checks": len(method_rows),
                      "files_verified": bool(verify_files),
                      "file_verification_scope": "analysis_data",
                      "verified_file_categories": verified_categories,
                      "schema_version": schema_version,
                      "report_hash_status": ("not_recorded" if report_hashes is None else
                                             "verified" if verify_files else "not_checked"),
                      "report_hashes_recorded": 0 if report_hashes is None else len(report_hashes),
                      "report_hashes_verified": len(reports) if verify_files and report_hashes is not None else 0,
                      "archive_hashes_recorded": archive_hashes_recorded,
                      "archive_hashes_verified": 0,
                      "protocol_snapshot_verified": False, "source_snapshots_verified": False,
                      "run_kind": run_kind}}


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


def bootstrap_mean_ci(values, *, seed, resamples=10000, confidence=0.95,
                      method="percentile", quantile_method="linear"):
    """Pointwise configured percentile interval for a mean; pass paired differences.

    One value must represent one independent batch, not one timing repetition.
    These intervals are not simultaneous or multiplicity-adjusted intervals.
    """
    validate_bootstrap_options(resamples=resamples, confidence=confidence, method=method,
                               quantile_method=quantile_method)
    values = np.asarray(values, dtype=float)
    _require(values.ndim == 1 and values.size > 0 and np.all(np.isfinite(values)),
             "Bootstrap values must be a finite nonempty one-dimensional sequence.")
    rng = np.random.Generator(np.random.PCG64(np.random.SeedSequence(seed)))
    indices = rng.integers(0, len(values), size=(resamples, len(values)))
    means = values[indices].mean(axis=1)
    # Decimal tails keep the existing 95% endpoints exactly 0.025 and 0.975.
    level = Decimal(str(confidence))
    quantiles = [float((1 - level) / 2), float((1 + level) / 2)]
    lower, upper = np.quantile(means, quantiles, method=quantile_method)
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
