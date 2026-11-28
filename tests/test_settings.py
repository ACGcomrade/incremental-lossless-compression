"""Analysis configuration must control calculation or fail explicitly."""

from copy import deepcopy
from fractions import Fraction
import json
from pathlib import Path

import numpy as np
import pytest

from reference_delta.analysis import bootstrap_mean_ci
from reference_delta.settings import validate_analysis_settings


@pytest.fixture
def config():
    path = Path(__file__).resolve().parents[1] / "experiment" / "phase1-experiment.json"
    return json.loads(path.read_text())


def test_fixed_example_grid_identity_and_primary_are_configured(config):
    original = deepcopy(config)
    settings = validate_analysis_settings(config)
    assert config == original
    assert settings["focus_p"] == Fraction(1, 10)
    assert settings["focus_k"] == 10
    assert settings["bootstrap"] == config["analysis"]["bootstrap"]
    assert settings["primary_comparison_index"] == 0
    assert settings["pilot_run_id"] == config["analysis"]["pilot_run_id"]
    # Equivalent probability spelling must not change the experiment's seed key.
    config["analysis"].update(primary_p_numerator=1, primary_p_denominator=10)
    assert validate_analysis_settings(config)["focus_k"] == 10
    config["analysis"]["comparisons"].reverse()
    reordered = validate_analysis_settings(config)
    assert reordered["primary_comparison_index"] == 0
    assert reordered["comparisons"][0]["index"] == 3


def test_analysis_probability_and_comparison_identifiers_follow_config(config):
    config["analysis"]["primary_p_numerator"] = 20
    settings = validate_analysis_settings(config)
    assert settings["focus_p"] == Fraction(1, 5)
    assert settings["focus_k"] == 20
    config["analysis"]["comparisons"][0]["index"] = 17
    assert validate_analysis_settings(config)["primary_comparison_index"] == 17


@pytest.mark.parametrize("path,value", [
    (("bootstrap", "confidence"), 0),
    (("bootstrap", "confidence"), 1),
    (("bootstrap", "confidence"), float("nan")),
    (("bootstrap", "confidence"), True),
    (("bootstrap", "method"), "basic"),
    (("bootstrap", "quantile_method"), "nearest"),
    (("bootstrap", "resamples"), True),
    (("bootstrap", "resamples"), 1),
    (("bootstrap", "seed"), -1),
    (("primary_p_numerator",), 51),
    (("primary_p_denominator",), 0),
    (("primary_p_numerator",), 10.0),
    (("pilot_run_id",), "../another-run"),
    (("planning_half_width_bytes",), -1),
])
def test_invalid_or_unsupported_analysis_options_are_rejected(config, path, value):
    target = config["analysis"]
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    with pytest.raises(ValueError):
        validate_analysis_settings(config)


@pytest.mark.parametrize("mutation", ["duplicate_index", "unknown_method", "two_primaries", "no_primary", "typo"])
def test_comparison_contract_is_explicit(config, mutation):
    comparisons = config["analysis"]["comparisons"]
    if mutation == "duplicate_index":
        comparisons[1]["index"] = comparisons[0]["index"]
    elif mutation == "unknown_method":
        comparisons[0]["method"] = "unknown"
    elif mutation == "two_primaries":
        comparisons[1]["role"] = "primary"
    elif mutation == "no_primary":
        comparisons[0]["role"] = "descriptive"
    else:
        config["analysis"]["bootstrap"]["resample"] = 100
    with pytest.raises(ValueError):
        validate_analysis_settings(config)


def test_measurement_only_configuration_needs_no_analysis_section(config):
    del config["analysis"]
    assert validate_analysis_settings(config) is None


def test_confidence_seed_and_resamples_change_the_actual_calculation():
    values = np.array([-30.0, -2.0, 1.0, 7.0, 25.0, 44.0, 100.0])
    seed, count = [20261111, 10, 0], 73
    rng = np.random.Generator(np.random.PCG64(np.random.SeedSequence(seed)))
    means = values[rng.integers(0, len(values), size=(count, len(values)))].mean(axis=1)
    expected_95 = tuple(np.quantile(means, [0.025, 0.975], method="linear"))
    expected_90 = tuple(np.quantile(means, [0.05, 0.95], method="linear"))
    original = bootstrap_mean_ci(values, seed=seed, resamples=count)
    changed = bootstrap_mean_ci(values, seed=seed, resamples=count, confidence=0.90)
    assert original == expected_95
    assert changed == expected_90
    assert changed != original
    assert changed[0] >= original[0] and changed[1] <= original[1]
    assert original != bootstrap_mean_ci(values, seed=[20261112, 10, 0], resamples=count)
    assert original != bootstrap_mean_ci(values, seed=seed, resamples=count + 5)
    assert original == bootstrap_mean_ci(values, seed=seed, resamples=count)


@pytest.mark.parametrize("options", [
    {"confidence": 0.0}, {"confidence": 1.0}, {"confidence": True},
    {"method": "basic"}, {"quantile_method": "nearest"}, {"resamples": True},
])
def test_bootstrap_api_itself_rejects_unsupported_options(options):
    with pytest.raises(ValueError):
        bootstrap_mean_ci([1, 2, 3], seed=1, **options)
