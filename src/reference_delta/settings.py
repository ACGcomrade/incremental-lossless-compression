"""Validate the executable analysis settings stored with an experiment."""

from fractions import Fraction
import math


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_bootstrap_options(*, resamples, confidence, method, quantile_method):
    """Reject numerical or algorithm options that the calculation cannot honor."""
    _require(type(resamples) is int and resamples >= 2,
             "Use at least two integer bootstrap resamples.")
    _require(type(confidence) in (int, float) and math.isfinite(confidence)
             and 0 < confidence < 1, "Bootstrap confidence must be strictly between zero and one.")
    _require(method == "percentile", "Only the percentile bootstrap method is supported.")
    _require(quantile_method == "linear", "Only the linear quantile method is supported.")


def validate_bootstrap_settings(settings):
    """Return supported bootstrap settings; never silently ignore an option."""
    required = {"resamples", "seed", "confidence", "method", "quantile_method"}
    _require(isinstance(settings, dict), "analysis.bootstrap must be an object.")
    _require(set(settings) == required,
             "analysis.bootstrap requires resamples, seed, confidence, method and quantile_method only.")
    _require(type(settings["seed"]) is int and settings["seed"] >= 0,
             "The bootstrap root seed must be a nonnegative integer.")
    validate_bootstrap_options(**{key: value for key, value in settings.items() if key != "seed"})
    return dict(settings)


def validate_analysis_settings(config):
    """Validate an optional analysis section and return resolved settings.

    Probabilities are matched to the experiment's integer grid. Comparison
    indices identify random streams independently of list order. The two
    optional planning_* fields record the earlier sample-count calculation;
    they do not control the analysis of the completed measurements.
    """
    if "analysis" not in config:
        return None
    settings = config["analysis"]
    required = {"primary_p_numerator", "primary_p_denominator", "comparisons",
                "bootstrap", "pilot_run_id"}
    planning = {"planning_half_width_bytes", "planning_max_pilot_paired_sd_bytes"}
    _require(isinstance(settings, dict), "analysis must be an object.")
    _require(required <= set(settings) and set(settings) <= required | planning,
             "Analysis settings contain missing or unsupported fields.")
    numerator, denominator = settings["primary_p_numerator"], settings["primary_p_denominator"]
    _require(type(numerator) is int and numerator >= 0
             and type(denominator) is int and denominator > 0,
             "The analysis probability needs a nonnegative integer numerator and positive denominator.")
    focus_p = Fraction(numerator, denominator)
    grid_denominator, indices = config["p_denominator"], config["p_indices"]
    _require(type(grid_denominator) is int and grid_denominator > 0
             and isinstance(indices, list) and all(type(k) is int for k in indices),
             "The experiment probability grid is invalid.")
    grid_index = focus_p * grid_denominator
    _require(0 <= focus_p <= Fraction(1, 2) and grid_index.denominator == 1
             and grid_index.numerator in indices,
             "The analysis probability must be present in the experiment grid.")

    comparisons = settings["comparisons"]
    _require(isinstance(comparisons, list) and bool(comparisons),
             "Analysis requires at least one comparison.")
    seen_indices, primary = set(), []
    for comparison in comparisons:
        _require(isinstance(comparison, dict)
                 and set(comparison) == {"index", "method", "baseline", "role"},
                 "Each comparison requires index, method, baseline and role only.")
        index = comparison["index"]
        _require(type(index) is int and index >= 0 and index not in seen_indices,
                 "Comparison indices must be unique nonnegative integers.")
        seen_indices.add(index)
        _require(comparison["method"] in config["methods"]
                 and comparison["baseline"] in config["methods"]
                 and comparison["method"] != comparison["baseline"],
                 "A comparison must name two different configured methods.")
        _require(comparison["role"] in ("primary", "descriptive"),
                 "Comparison role must be primary or descriptive.")
        if comparison["role"] == "primary":
            primary.append(index)
    _require(len(primary) == 1, "Analysis requires exactly one primary comparison.")

    run_id = settings["pilot_run_id"]
    _require(isinstance(run_id, str) and bool(run_id)
             and run_id not in (".", "..") and "/" not in run_id and "\\" not in run_id,
             "pilot_run_id must identify one saved run directory.")
    for name in planning & set(settings):
        value = settings[name]
        _require(type(value) in (int, float) and math.isfinite(value) and value > 0,
                 f"{name} must be a finite positive planning value.")
    return {
        "focus_p": focus_p, "focus_k": grid_index.numerator,
        "comparisons": [dict(item) for item in comparisons],
        "primary_comparison_index": primary[0],
        "bootstrap": validate_bootstrap_settings(settings["bootstrap"]),
        "pilot_run_id": run_id,
    }
