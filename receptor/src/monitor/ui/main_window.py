"""Janela principal da aplicação."""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from .. import config
from ..domain.models import Evaluation, HydroParams, Sample
from ..services.collector import Collector
from .connection_bar import ConnectionBar
from .history_chart import HistoryChart
from .settings_panel import SettingsPanel
from .state_card import StateCard


class MainWindow(QMainWindow):
    """Monta a barra de conexão, o cartão, os parâmetros e o gráfico."""

    def __init__(self, collector: Collector) -> None:
        """Monta o layout e conecta os sinais do ``Collector``."""
        super().__init__()
        self._collector = collector

        self.setWindowTitle(config.APP_NAME)
        self.resize(1180, 720)

        params = collector.params

        self._bar = ConnectionBar(default_port=params.esp_port)
        self._card = StateCard()
        self._settings = SettingsPanel()
        self._chart = HistoryChart(params.chart_window)

        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.addWidget(self._bar)
        left.addWidget(self._card)
        left.addWidget(self._settings)
        left.addStretch(1)

        left_widget = QWidget()
        left_widget.setLayout(left)
        left_widget.setMinimumWidth(360)
        left_widget.setMaximumWidth(430)

        central = QWidget()
        layout = QHBoxLayout(central)
        layout.addWidget(left_widget)
        layout.addWidget(self._chart, 1)
        self.setCentralWidget(central)

        self._session_label = QLabel("Sessão: —")
        self._stats_label = QLabel("0 amostras · 0 lotes")
        self._timing_label = QLabel("tempo inferido: —")
        self._db_label = QLabel(f"banco: {collector.db_path}")
        self.statusBar().addPermanentWidget(self._session_label)
        self.statusBar().addPermanentWidget(self._stats_label)
        self.statusBar().addPermanentWidget(self._timing_label)
        self.statusBar().addPermanentWidget(self._db_label)

        self._settings.load(params)
        self._chart.fill(collector.initial_samples())

        self._bar.connect_requested.connect(collector.connect_to)
        self._bar.disconnect_requested.connect(collector.disconnect)
        self._settings.apply_requested.connect(self._on_apply_params)

        collector.state_changed.connect(self._on_state_changed)
        collector.session_changed.connect(self._on_session_changed)
        collector.samples_added.connect(self._on_samples_added)
        collector.evaluation_changed.connect(self._on_evaluation)
        collector.params_changed.connect(self._on_params_changed)
        collector.stats_changed.connect(self._on_stats)
        collector.timing_changed.connect(self._on_timing_changed)

    def _on_state_changed(self, status: str, detail: str) -> None:
        """Repassa o estado do enlace para a barra de conexão."""
        self._bar.set_status(status, detail)

    def _on_session_changed(self, connection_id: int) -> None:
        """Limpa o gráfico e reinicia os contadores para a nova sessão."""
        self._chart.clear()
        self._session_label.setText(f"Sessão: {connection_id}")
        self._stats_label.setText("0 amostras · 0 lotes")
        self._bar.set_last_sample_ms(0)
        self._card.set_evaluation(None)

    def _on_samples_added(self, samples: list[Sample]) -> None:
        """Adiciona pontos ao gráfico e atualiza o frescor da conexão."""
        self._chart.add_samples(samples)
        if samples:
            self._bar.set_last_sample_ms(samples[-1].received_at_ms)

    def _on_evaluation(self, evaluation: Evaluation) -> None:
        """Atualiza o cartão de estado com a avaliação corrente."""
        self._card.set_evaluation(evaluation)

    def _on_params_changed(self, params: HydroParams) -> None:
        """Sincroniza painel, janela do gráfico e porta da barra."""
        self._settings.load(params)
        self._chart.set_limit(params.chart_window)
        self._bar.set_port(params.esp_port)

    def _on_stats(self, samples: int, batches: int) -> None:
        """Atualiza os contadores exibidos na barra de status."""
        self._stats_label.setText(f"{samples} amostras · {batches} lotes")

    def _on_timing_changed(self, mode: str, drift_s: float) -> None:
        """Mostra o modo de timestamp e o desvio médio entre os modos."""
        other = "batch" if mode == "index" else "index"
        self._timing_label.setText(
            "tempo inferido: %s · desvio vs %s: %.1f s" % (mode, other, drift_s)
        )

    def _on_apply_params(self, params: HydroParams) -> None:
        """Valida e aplica os parâmetros, exibindo os erros ao usuário."""
        params = replace(params, esp_port=self._bar.port())
        errors = self._collector.apply_params(params)
        if errors:
            QMessageBox.warning(self, "Parâmetros inválidos", "\n".join(errors))

    def closeEvent(self, event) -> None:
        """Encerra a sessão antes de fechar a janela."""
        self._collector.shutdown()
        super().closeEvent(event)
