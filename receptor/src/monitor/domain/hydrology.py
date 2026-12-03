"""Tendência e classificação em enchente/seca."""

from __future__ import annotations

from collections.abc import Sequence

from .models import Evaluation, HydroParams, PredictionState, Sample


def linear_slope_cm_per_min(points: Sequence[tuple[float, float]]) -> float:
    """Inclinação (cm/min) por mínimos quadrados sobre (t_s, distância_cm)."""
    count = len(points)
    if count < 2:
        return 0.0

    mean_t = sum(point[0] for point in points) / count
    mean_y = sum(point[1] for point in points) / count
    numerator = sum((t - mean_t) * (y - mean_y) for t, y in points)
    denominator = sum((t - mean_t) ** 2 for t, _ in points)
    if denominator <= 0.0:
        return 0.0
    return numerator / denominator * 60.0


def _valid_samples(samples: Sequence[Sample]) -> list[Sample]:
    """Descarta outliers e ordena as amostras pelo tempo inferido."""
    return sorted(
        (sample for sample in samples if not sample.is_outlier),
        key=lambda sample: sample.sample_time_ms,
    )


def evaluate(samples: Sequence[Sample], params: HydroParams) -> Evaluation:
    """Classifica a tendência da janela deslizante mais recente.

    Descarta outliers, recorta as amostras dentro de ``eval_window_s`` contadas
    a partir da última válida, ajusta uma reta por mínimos quadrados e aplica os
    limiares estritos de enchente/seca. Devolve ``indeterminado`` quando há
    menos de ``min_samples`` amostras válidas na janela.
    """
    valid = _valid_samples(samples)
    if not valid:
        return Evaluation(PredictionState.UNKNOWN, 0.0, 0.0, 0, 0, 0, ("sem amostras válidas",))

    last = valid[-1]
    window_ms = int(params.eval_window_s * 1000)
    start_ms = last.sample_time_ms - window_ms
    window = [sample for sample in valid if sample.sample_time_ms >= start_ms]

    if len(window) < params.min_samples:
        return Evaluation(
            PredictionState.UNKNOWN,
            0.0,
            last.distance_cm,
            window[0].sample_time_ms if window else last.sample_time_ms,
            last.sample_time_ms,
            len(window),
            (f"amostras insuficientes ({len(window)} < {params.min_samples})",),
        )

    origin_ms = window[0].sample_time_ms
    points = [((sample.sample_time_ms - origin_ms) / 1000.0, sample.distance_cm) for sample in window]
    rise_rate = -linear_slope_cm_per_min(points)
    distance = last.distance_cm

    reasons: list[str] = [
        f"taxa {rise_rate:+.1f} cm/min",
        f"distância {distance:.1f} cm",
        f"{len(window)} amostras na janela",
    ]

    if rise_rate > params.flood_rise_cm_min and distance < params.flood_distance_cm:
        state = PredictionState.FLOOD
        reasons.append("subida acima do limiar e distância abaixo do limite")
    elif rise_rate < -params.drought_fall_cm_min and distance < params.drought_distance_cm:
        state = PredictionState.DROUGHT
        reasons.append("descida acima do limiar e distância abaixo do limite")
    else:
        state = PredictionState.NORMAL
        reasons.append("sem condição de enchente ou seca")

    return Evaluation(
        state,
        rise_rate,
        distance,
        window[0].sample_time_ms,
        last.sample_time_ms,
        len(window),
        tuple(reasons),
    )


def validate_params(params: HydroParams) -> list[str]:
    """Valida os parâmetros; devolve a lista de erros (vazia = válido)."""
    errors: list[str] = []

    if not 0.0 < params.flood_rise_cm_min <= 1000.0:
        errors.append("Subida para enchente deve ficar entre 0,1 e 1000 cm/min.")
    if not 0.0 < params.drought_fall_cm_min <= 1000.0:
        errors.append("Descida para seca deve ficar entre 0,1 e 1000 cm/min.")
    if not 0.0 <= params.max_distance_cm <= 2000.0:
        errors.append("Distância máxima deve ficar entre 0 e 2000 cm (0 desativa).")

    upper = params.max_distance_cm if params.max_distance_cm > 0.0 else 2000.0
    if not 0.0 <= params.flood_distance_cm <= upper:
        errors.append(f"Distância para enchente deve ficar entre 0 e {upper:.0f} cm.")
    if not 0.0 <= params.drought_distance_cm <= upper:
        errors.append(f"Distância para seca deve ficar entre 0 e {upper:.0f} cm.")

    if not 1.0 <= params.eval_window_s <= 120.0:
        errors.append("Janela de avaliação deve ficar entre 1 e 120 s.")
    if not 50 <= params.sample_interval_ms <= 5000:
        errors.append("Intervalo de coleta deve ficar entre 50 e 5000 ms.")
    if not 2 <= params.min_samples <= 200:
        errors.append("Amostras mínimas deve ficar entre 2 e 200.")
    if not 5 <= params.chart_window <= 500:
        errors.append("Amostras no gráfico deve ficar entre 5 e 500.")
    if not 1 <= params.esp_port <= 65535:
        errors.append("Porta deve ficar entre 1 e 65535.")

    if params.sample_interval_ms > 0:
        needed = params.eval_window_s * 1000.0 / params.sample_interval_ms
        if needed < params.min_samples:
            errors.append("Janela/intervalo não comportam as amostras mínimas.")

    return errors
