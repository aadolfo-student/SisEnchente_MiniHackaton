from __future__ import annotations

import random

import pytest

from src.monitor.domain.hydrology import (
    evaluate,
    linear_slope_cm_per_min,
    validate_params,
)
from src.monitor.domain.models import HydroParams, PredictionState, Sample


def make_samples(
    distances: list[float],
    start_ms: int = 0,
    step_ms: int = 500,
    outlier_indexes: tuple[int, ...] = (),
) -> list[Sample]:
    """Cria amostras em intervalos regulares a partir de uma lista de distâncias."""
    return [
        Sample(
            connection_id=1,
            seq=index,
            batch_seq=index // 6,
            distance_cm=float(distance),
            sample_time_ms=start_ms + index * step_ms,
            received_at_ms=start_ms + index * step_ms,
            is_outlier=index in outlier_indexes,
        )
        for index, distance in enumerate(distances)
    ]


def linear(start: float, end: float, count: int = 21) -> list[float]:
    """Gera ``count`` valores distribuídos linearmente entre ``start`` e ``end``."""
    step = (end - start) / (count - 1)
    return [start + step * index for index in range(count)]


def test_slope_on_linear_series():
    points = [(index * 0.5, 40.0 - 1.6 * index) for index in range(21)]
    assert linear_slope_cm_per_min(points) == pytest.approx(-192.0)


def test_flood_scenario():
    evaluation = evaluate(make_samples(linear(40, 8)), HydroParams())
    assert evaluation.state is PredictionState.FLOOD
    assert evaluation.rise_rate_cm_min == pytest.approx(192.0)
    assert evaluation.distance_cm == pytest.approx(8.0)


def test_drought_scenario():
    evaluation = evaluate(make_samples(linear(5, 18)), HydroParams())
    assert evaluation.state is PredictionState.DROUGHT
    assert evaluation.rise_rate_cm_min == pytest.approx(-78.0)


def test_fast_rise_far_from_sensor_is_normal():
    evaluation = evaluate(make_samples(linear(60, 28)), HydroParams())
    assert evaluation.state is PredictionState.NORMAL


def test_fast_fall_far_from_sensor_is_normal():
    evaluation = evaluate(make_samples(linear(60, 30)), HydroParams())
    assert evaluation.state is PredictionState.NORMAL


def test_noise_is_normal():
    rng = random.Random(7)
    values = [40.0 + rng.uniform(-0.5, 0.5) for _ in range(21)]
    evaluation = evaluate(make_samples(values), HydroParams())
    assert evaluation.state is PredictionState.NORMAL


def test_threshold_comparison_is_strict():
    samples = make_samples(linear(11, 10))
    rate = evaluate(samples, HydroParams()).rise_rate_cm_min
    evaluation = evaluate(samples, HydroParams(flood_rise_cm_min=rate))
    assert evaluation.state is PredictionState.NORMAL


def test_outlier_is_excluded_from_level_and_rate():
    distances = linear(40, 8)
    evaluation = evaluate(make_samples(distances, outlier_indexes=(18, 19, 20)), HydroParams())
    assert evaluation.state is PredictionState.NORMAL
    assert evaluation.distance_cm == pytest.approx(12.8)


def test_insufficient_samples_is_unknown():
    evaluation = evaluate(make_samples(linear(40, 39, count=3)), HydroParams())
    assert evaluation.state is PredictionState.UNKNOWN
    assert evaluation.window_samples == 3


def test_no_samples_is_unknown():
    evaluation = evaluate([], HydroParams())
    assert evaluation.state is PredictionState.UNKNOWN


def test_window_discards_old_samples():
    old = make_samples([100.0] * 20, start_ms=-100_000, step_ms=5_000)
    recent = make_samples(linear(40, 8), start_ms=0)
    evaluation = evaluate(old + recent, HydroParams())
    assert evaluation.window_samples == 21
    assert evaluation.state is PredictionState.FLOOD


def test_validate_default_params():
    assert validate_params(HydroParams()) == []


def test_validate_rejects_incompatible_window():
    params = HydroParams(eval_window_s=1.0, sample_interval_ms=500, min_samples=10)
    errors = validate_params(params)
    assert errors
