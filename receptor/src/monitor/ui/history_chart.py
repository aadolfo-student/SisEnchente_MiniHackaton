"""Gráfico de linha com as últimas coletas."""

from __future__ import annotations

from PySide6.QtCharts import QChart, QChartView, QDateTimeAxis, QLineSeries, QValueAxis
from PySide6.QtCore import QDateTime, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QCheckBox, QVBoxLayout, QWidget

from ..domain.models import Sample


class HistoryChart(QWidget):
    """Exibe a distância das últimas N amostras em função do tempo."""

    def __init__(self, limit: int = 30, parent: QWidget | None = None) -> None:
        """Monta série, eixos, visualização e o controle de inversão."""
        super().__init__(parent)

        self._limit = max(1, int(limit))
        self._points: list[tuple[int, float]] = []

        self._series = QLineSeries()
        self._series.setName("distância")

        self._chart = QChart()
        self._chart.addSeries(self._series)
        self._chart.legend().setVisible(False)

        self._axis_x = QDateTimeAxis()
        self._axis_x.setTitleText("horário")
        self._axis_x.setFormat("hh:mm:ss")
        self._axis_x.setTickCount(5)
        self._chart.addAxis(self._axis_x, Qt.AlignmentFlag.AlignBottom)
        self._series.attachAxis(self._axis_x)

        self._axis_y = QValueAxis()
        self._axis_y.setTitleText("distância (cm) — menor = água mais alta")
        self._axis_y.setLabelFormat("%.0f")
        self._chart.addAxis(self._axis_y, Qt.AlignmentFlag.AlignLeft)
        self._series.attachAxis(self._axis_y)

        self._view = QChartView(self._chart)
        self._view.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._view.setMinimumHeight(320)

        self._invert = QCheckBox("Inverter eixo (nível cresce para cima)")
        self._invert.setToolTip(
            "Inverte o eixo Y: distâncias menores passam a aparecer no topo."
        )
        self._invert.toggled.connect(self._axis_y.setReverse)

        layout = QVBoxLayout(self)
        layout.addWidget(self._view, 1)
        layout.addWidget(self._invert)

        self.set_limit(self._limit)

    def set_limit(self, limit: int) -> None:
        """Muda a janela de pontos, descarta excedentes e reajusta o título."""
        self._limit = max(1, int(limit))
        excess = len(self._points) - self._limit
        if excess > 0:
            del self._points[:excess]
        self._chart.setTitle(f"Últimas {self._limit} coletas")
        self._rebuild()

    def clear(self) -> None:
        """Remove todos os pontos exibidos."""
        self._points.clear()
        self._rebuild()

    def add_samples(self, samples: list[Sample]) -> None:
        """Acrescenta amostras respeitando o limite de pontos."""
        for sample in samples:
            self._points.append(
                (int(sample.sample_time_ms), float(sample.distance_cm))
            )
        if len(self._points) > self._limit:
            del self._points[: len(self._points) - self._limit]
        self._rebuild()

    def fill(self, samples: list[Sample]) -> None:
        """Substitui o conteúdo atual pelo conjunto informado."""
        self.clear()
        self.add_samples(samples)

    def _rebuild(self) -> None:
        """Reconstrói a série a partir da lista de pontos."""
        self._series.clear()
        for time_ms, value in self._points:
            self._series.append(float(time_ms), value)
        self._apply_axes()

    def _apply_axes(self) -> None:
        """Ajusta as faixas dos eixos ao conjunto atual de pontos."""
        if not self._points:
            self._axis_y.setRange(0.0, 100.0)
            now = QDateTime.currentDateTime()
            self._axis_x.setRange(now.addSecs(-15), now)
            return

        values = [value for _, value in self._points]
        low = min(values)
        high = max(values)
        padding = max(1.0, (high - low) * 0.1)
        self._axis_y.setRange(max(0.0, low - padding), high + padding)

        first_ms = self._points[0][0]
        last_ms = self._points[-1][0]
        if last_ms - first_ms < 1000:
            first_ms -= 500
            last_ms += 500
        self._axis_x.setRange(
            QDateTime.fromMSecsSinceEpoch(first_ms),
            QDateTime.fromMSecsSinceEpoch(last_ms),
        )
