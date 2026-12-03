"""Cartão com o estado atual da previsão de tendência."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

from ..domain.models import Evaluation, PredictionState

_COLORS = {
    PredictionState.FLOOD: "#c0392b",
    PredictionState.DROUGHT: "#b9770e",
    PredictionState.NORMAL: "#1e8449",
    PredictionState.UNKNOWN: "#5d6d7e",
}

_TITLES = {
    PredictionState.FLOOD: "ENCHENTE",
    PredictionState.DROUGHT: "SECA",
    PredictionState.NORMAL: "NORMAL",
    PredictionState.UNKNOWN: "INDETERMINADO",
}


def _fmt(value: float) -> str:
    """Formata um número com uma casa decimal e vírgula."""
    return f"{value:.1f}".replace(".", ",")


class StateCard(QFrame):
    """Exibe estado, taxa e distância da última avaliação."""

    def __init__(self, parent: QWidget | None = None) -> None:
        """Cria os rótulos e aplica o estado inicial."""
        super().__init__(parent)
        self.setObjectName("stateCard")
        self.setMinimumHeight(170)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(4)

        self._state_label = QLabel()
        font = self._state_label.font()
        font.setPointSize(22)
        font.setBold(True)
        self._state_label.setFont(font)
        self._state_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._rate_label = QLabel()
        self._rate_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._distance_label = QLabel()
        self._distance_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._note_label = QLabel()
        self._note_label.setWordWrap(True)
        self._note_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        layout.addWidget(self._state_label)
        layout.addWidget(self._rate_label)
        layout.addWidget(self._distance_label)
        layout.addWidget(self._note_label)

        self.set_evaluation(None)

    def set_evaluation(self, evaluation: Evaluation | None) -> None:
        """Atualiza textos, cores e tooltip conforme a avaliação recebida."""
        if evaluation is None:
            state = PredictionState.UNKNOWN
            rate_text = "taxa --"
            distance_text = "distância --"
            note = "Aguardando dados."
            tooltip = ""
        else:
            state = evaluation.state
            rate_text = f"taxa {_fmt(evaluation.rise_rate_cm_min)} cm/min"
            distance_text = f"distância {_fmt(evaluation.distance_cm)} cm"
            if state is PredictionState.UNKNOWN:
                note = "Aguardando amostras suficientes."
                if evaluation.window_samples == 0:
                    rate_text = "taxa --"
                    distance_text = "distância --"
            else:
                note = "Previsão de tendência — não indica enchente/seca em curso."
            tooltip = " · ".join(evaluation.reasons)

        self._state_label.setText(_TITLES[state])
        self._rate_label.setText(rate_text)
        self._distance_label.setText(distance_text)
        self._note_label.setText(note)
        self.setToolTip(tooltip)
        self.setStyleSheet(
            "QFrame#stateCard { background-color: %s; border-radius: 8px; }"
            "QFrame#stateCard QLabel { color: white; }" % _COLORS[state]
        )
