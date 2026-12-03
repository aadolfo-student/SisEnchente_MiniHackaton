"""Modelos de domínio compartilhados pelas camadas."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class ConnectionStatus(StrEnum):
    """Estado do enlace TCP com o ESP32."""

    DISCONNECTED = "desconectado"
    CONNECTING = "conectando"
    CONNECTED = "conectado"
    RECONNECTING = "reconectando"
    ERROR = "erro"


class PredictionState(StrEnum):
    """Resultado da avaliação de tendência."""

    FLOOD = "enchente"
    DROUGHT = "seca"
    NORMAL = "normal"
    UNKNOWN = "indeterminado"


class TimestampMode(StrEnum):
    """Estratégia de inferência do instante de coleta."""

    INDEX = "index"
    BATCH = "batch"


@dataclass(frozen=True, slots=True)
class Sample:
    """Uma coleta do sensor, com o instante inferido."""

    connection_id: int
    seq: int
    batch_seq: int
    distance_cm: float
    sample_time_ms: int
    received_at_ms: int
    is_outlier: bool = False
    payload_json: str = "{}"


@dataclass(frozen=True, slots=True)
class HydroParams:
    """Parâmetros ajustáveis do sistema."""

    flood_rise_cm_min: float = 6.0
    flood_distance_cm: float = 12.0
    drought_fall_cm_min: float = 2.0
    drought_distance_cm: float = 20.0
    eval_window_s: float = 10.0
    sample_interval_ms: int = 500
    min_samples: int = 4
    max_distance_cm: float = 0.0
    chart_window: int = 30
    esp_port: int = 1024
    timestamp_mode: TimestampMode = TimestampMode.INDEX


@dataclass(frozen=True, slots=True)
class Evaluation:
    """Saída do motor de avaliação para uma janela de amostras."""

    state: PredictionState
    rise_rate_cm_min: float
    distance_cm: float
    window_start_ms: int
    window_end_ms: int
    window_samples: int
    reasons: tuple[str, ...] = ()
