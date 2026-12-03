"""Painel de parâmetros ajustáveis."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..domain.models import HydroParams, TimestampMode


def _double(minimum: float, maximum: float, step: float, suffix: str) -> QDoubleSpinBox:
    """Cria um spin de ponto flutuante com faixa, passo e sufixo."""
    spin = QDoubleSpinBox()
    spin.setDecimals(1)
    spin.setRange(minimum, maximum)
    spin.setSingleStep(step)
    spin.setSuffix(suffix)
    return spin


def _integer(minimum: int, maximum: int, step: int, suffix: str) -> QSpinBox:
    """Cria um spin inteiro com faixa, passo e sufixo."""
    spin = QSpinBox()
    spin.setRange(minimum, maximum)
    spin.setSingleStep(step)
    spin.setSuffix(suffix)
    return spin


class SettingsPanel(QGroupBox):
    """Formulário com os limiares e demais parâmetros do sistema."""

    apply_requested = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        """Monta o formulário de parâmetros e os botões de ação."""
        super().__init__("Parâmetros", parent)

        self._flood_rise = _double(0.1, 1000.0, 0.1, " cm/min")
        self._flood_distance = _double(0.0, 2000.0, 0.5, " cm")
        self._drought_fall = _double(0.1, 1000.0, 0.1, " cm/min")
        self._drought_distance = _double(0.0, 2000.0, 0.5, " cm")
        self._window = _double(1.0, 120.0, 0.5, " s")
        self._interval = _integer(50, 5000, 50, " ms")
        self._min_samples = _integer(2, 200, 1, " amostras")
        self._max_distance = _double(0.0, 2000.0, 10.0, " cm")
        self._max_distance.setSpecialValueText("desativado")
        self._chart_window = _integer(5, 500, 5, " amostras")
        self._port = _integer(1, 65535, 1, "")

        self._mode = QComboBox()
        self._mode.addItem("index — t0 + seq × intervalo", TimestampMode.INDEX.value)
        self._mode.addItem("batch — ancorado na chegada", TimestampMode.BATCH.value)

        form = QFormLayout()
        form.addRow("Subida p/ enchente", self._flood_rise)
        form.addRow("Distância p/ enchente", self._flood_distance)
        form.addRow("Descida p/ seca", self._drought_fall)
        form.addRow("Distância p/ seca", self._drought_distance)
        form.addRow("Janela de avaliação", self._window)
        form.addRow("Intervalo de coleta", self._interval)
        form.addRow("Amostras mínimas", self._min_samples)
        form.addRow("Distância máxima", self._max_distance)
        form.addRow("Amostras no gráfico", self._chart_window)
        form.addRow("Porta do ESP", self._port)
        form.addRow("Modo de timestamp", self._mode)

        self._apply = QPushButton("Aplicar")
        self._restore = QPushButton("Padrões")
        self._apply.clicked.connect(self._on_apply)
        self._restore.clicked.connect(self._on_restore)

        buttons = QHBoxLayout()
        buttons.addWidget(self._apply)
        buttons.addWidget(self._restore)
        buttons.addStretch(1)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addLayout(buttons)

    def load(self, params: HydroParams) -> None:
        """Preenche os campos a partir de ``params``."""
        self._flood_rise.setValue(params.flood_rise_cm_min)
        self._flood_distance.setValue(params.flood_distance_cm)
        self._drought_fall.setValue(params.drought_fall_cm_min)
        self._drought_distance.setValue(params.drought_distance_cm)
        self._window.setValue(params.eval_window_s)
        self._interval.setValue(params.sample_interval_ms)
        self._min_samples.setValue(params.min_samples)
        self._max_distance.setValue(params.max_distance_cm)
        self._chart_window.setValue(params.chart_window)
        self._port.setValue(params.esp_port)

        index = self._mode.findData(params.timestamp_mode.value)
        if index >= 0:
            self._mode.setCurrentIndex(index)

    def params(self) -> HydroParams:
        """Lê os campos e monta um ``HydroParams``."""
        return HydroParams(
            flood_rise_cm_min=self._flood_rise.value(),
            flood_distance_cm=self._flood_distance.value(),
            drought_fall_cm_min=self._drought_fall.value(),
            drought_distance_cm=self._drought_distance.value(),
            eval_window_s=self._window.value(),
            sample_interval_ms=self._interval.value(),
            min_samples=self._min_samples.value(),
            max_distance_cm=self._max_distance.value(),
            chart_window=self._chart_window.value(),
            esp_port=self._port.value(),
            timestamp_mode=TimestampMode(self._mode.currentData()),
        )

    def _on_apply(self) -> None:
        """Emite os parâmetros preenchidos para validação/aplicação."""
        self.apply_requested.emit(self.params())

    def _on_restore(self) -> None:
        """Confirma com o usuário e emite os valores padrão."""
        answer = QMessageBox.question(
            self,
            "Restaurar padrões",
            "Restaurar todos os parâmetros para os valores padrão?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        defaults = HydroParams()
        self.load(defaults)
        self.apply_requested.emit(defaults)
