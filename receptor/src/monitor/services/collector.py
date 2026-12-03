"""Orquestra conexão, persistência e avaliação."""

from __future__ import annotations

import json
from dataclasses import replace

from PySide6.QtCore import QObject, Signal

from .. import config
from ..domain.hydrology import evaluate, validate_params
from ..domain.models import (
    Evaluation,
    HydroParams,
    PredictionState,
    Sample,
    TimestampMode,
)
from ..infra.repository import Repository
from ..infra.tcp_client import EspClient
from ..infra.timestamps import SampleClock


class Collector(QObject):
    """Liga o cliente TCP ao banco, ao avaliador e à interface."""

    state_changed = Signal(str, str)
    session_changed = Signal(int)
    samples_added = Signal(list)
    evaluation_changed = Signal(object)
    params_changed = Signal(object)
    stats_changed = Signal(int, int)
    timing_changed = Signal(str, float)

    def __init__(self, repository: Repository, parent: QObject | None = None) -> None:
        """Carrega os parâmetros persistidos e liga os sinais do cliente."""
        super().__init__(parent)

        self._repo = repository
        self._params = repository.load_params()

        self._client = EspClient(self)
        self._client.state_changed.connect(self._on_state_changed)
        self._client.session_started.connect(self._on_session_started)
        self._client.frame_received.connect(self._on_frame_received)
        self._client.session_ended.connect(self._on_session_ended)

        self._connection_id: int | None = None
        self._clock: SampleClock | None = None
        self._batch_seq = 0
        self._sample_count = 0
        self._batch_count = 0
        self._last_sample_ms = 0
        self._session_started_ms = 0
        self._last_published: PredictionState | None = None

        self._shadow: SampleClock | None = None
        self._drift_sum = 0
        self._drift_count = 0

    @property
    def params(self) -> HydroParams:
        """Parâmetros em uso, persistidos em ``settings``."""
        return self._params

    @property
    def db_path(self):
        """Caminho do banco SQLite em uso."""
        return self._repo.path

    @property
    def is_active(self) -> bool:
        """Há conexão em andamento ou tentativa de reconexão."""
        return self._client.is_active

    @property
    def last_sample_ms(self) -> int:
        """Instante de chegada (epoch ms) do último lote recebido."""
        return self._last_sample_ms

    @property
    def sample_count(self) -> int:
        """Quantidade de amostras recebidas na sessão atual."""
        return self._sample_count

    @property
    def batch_count(self) -> int:
        """Quantidade de lotes recebidos na sessão atual."""
        return self._batch_count

    def initial_samples(self) -> list[Sample]:
        """Amostras da sessão mais recente para semear o gráfico ao abrir."""
        return self._repo.last_samples(self._params.chart_window)

    def connect_to(self, ip: str, port: int) -> None:
        """Conecta ao ESP e persiste a porta escolhida pelo usuário."""
        if int(port) != self._params.esp_port:
            self._params = replace(self._params, esp_port=int(port))
            self._repo.save_params(self._params)
            self.params_changed.emit(self._params)
        self._client.connect_to(ip, port)

    def disconnect(self) -> None:
        """Encerra a conexão e a sessão atual."""
        self._client.disconnect_from_host()

    def apply_params(self, params: HydroParams) -> list[str]:
        """Valida, persiste e aplica os parâmetros; reavalia a janela aberta.

        Devolve a lista de erros de validação (vazia quando aplicado).
        """
        errors = validate_params(params)
        if errors:
            return errors

        self._params = params
        self._repo.save_params(params)
        if self._clock is not None:
            self._clock.reconfigure(params.timestamp_mode, params.sample_interval_ms)
        if self._shadow is not None:
            self._shadow.reconfigure(
                self._other_mode(params.timestamp_mode), params.sample_interval_ms
            )
        self._drift_sum = 0
        self._drift_count = 0
        self.params_changed.emit(params)
        self.timing_changed.emit(params.timestamp_mode.value, 0.0)

        if self._connection_id is not None:
            self._evaluate(config.now_ms())
        return []

    def shutdown(self) -> None:
        """Encerra a sessão; chamado ao fechar a aplicação."""
        self._client.disconnect_from_host()

    def _on_state_changed(self, status: str, detail: str) -> None:
        """Reemite o estado do cliente para a interface."""
        self.state_changed.emit(status, detail)

    def _on_session_started(self, ip: str, port: int, t0_ms: int) -> None:
        """Cria a sessão no banco e reinicia relógios e estatísticas."""
        self._connection_id = self._repo.start_connection(
            ip, port, t0_ms, self._params.timestamp_mode
        )
        self._clock = SampleClock(
            self._params.timestamp_mode, self._params.sample_interval_ms
        )
        self._clock.reset(t0_ms)
        self._shadow = SampleClock(
            self._other_mode(self._params.timestamp_mode),
            self._params.sample_interval_ms,
        )
        self._shadow.reset(t0_ms)

        self._batch_seq = 0
        self._sample_count = 0
        self._batch_count = 0
        self._last_sample_ms = 0
        self._session_started_ms = t0_ms
        self._last_published = None
        self._drift_sum = 0
        self._drift_count = 0

        self.session_changed.emit(self._connection_id)
        self.stats_changed.emit(0, 0)
        self.timing_changed.emit(self._params.timestamp_mode.value, 0.0)

    def _on_session_ended(self, reason: str) -> None:
        """Fecha a sessão no banco e descarta o estado corrente."""
        if self._connection_id is not None:
            self._repo.finish_connection(
                self._connection_id, config.now_ms(), reason
            )
        self._connection_id = None
        self._clock = None
        self._shadow = None

    def _on_frame_received(self, distances: list[float], received_at_ms: int) -> None:
        """Persiste o lote, atualiza o diagnóstico e dispara a avaliação."""
        if self._connection_id is None or self._clock is None or not distances:
            return

        self._batch_seq += 1
        stamps = self._clock.next_batch(len(distances), received_at_ms)

        if self._shadow is not None:
            shadow_stamps = self._shadow.next_batch(len(distances), received_at_ms)
            for (_, active_ms), (_, shadow_ms) in zip(stamps, shadow_stamps):
                self._drift_sum += abs(active_ms - shadow_ms)
                self._drift_count += 1
            if self._drift_count:
                average_ms = self._drift_sum / self._drift_count
                self.timing_changed.emit(
                    self._params.timestamp_mode.value, average_ms / 1000.0
                )

        samples: list[Sample] = []
        for (seq, sample_ms), distance in zip(stamps, distances):
            samples.append(
                Sample(
                    connection_id=self._connection_id,
                    seq=seq,
                    batch_seq=self._batch_seq,
                    distance_cm=float(distance),
                    sample_time_ms=sample_ms,
                    received_at_ms=received_at_ms,
                    is_outlier=self._is_outlier(distance),
                    payload_json=json.dumps(
                        {"ultrassom": distance}, ensure_ascii=False
                    ),
                )
            )

        self._repo.insert_batch(samples)

        self._sample_count += len(samples)
        self._batch_count += 1
        self._last_sample_ms = received_at_ms

        self.samples_added.emit(samples)
        self.stats_changed.emit(self._sample_count, self._batch_count)
        self._evaluate(received_at_ms)

    @staticmethod
    def _other_mode(mode: TimestampMode) -> TimestampMode:
        """Devolve o modo de timestamp alternativo (usado no desvio médio)."""
        return (
            TimestampMode.BATCH
            if mode is TimestampMode.INDEX
            else TimestampMode.INDEX
        )

    def _is_outlier(self, distance: float) -> bool:
        """Indica se a leitura deve ser ignorada pela avaliação."""
        if distance <= 0.0:
            return True
        return (
            self._params.max_distance_cm > 0.0
            and distance > self._params.max_distance_cm
        )

    def _evaluate(self, now_ms: int) -> None:
        """Avalia a janela corrente e grava a predição quando o estado muda."""
        if self._connection_id is None:
            return

        if now_ms - self._session_started_ms < config.WARMUP_MS:
            self.evaluation_changed.emit(
                Evaluation(
                    PredictionState.UNKNOWN, 0.0, 0.0, 0, now_ms, 0, ("aquecimento",)
                )
            )
            return

        window_ms = int(self._params.eval_window_s * 1000)
        samples = self._repo.samples_since(
            self._connection_id, now_ms - 2 * window_ms
        )
        evaluation = evaluate(samples, self._params)
        self.evaluation_changed.emit(evaluation)

        if evaluation.state != self._last_published:
            last_sample_id = self._repo.last_sample_id(self._connection_id)
            if last_sample_id is not None:
                self._repo.record_prediction(
                    self._connection_id, last_sample_id, evaluation, self._params
                )
            self._last_published = evaluation.state
