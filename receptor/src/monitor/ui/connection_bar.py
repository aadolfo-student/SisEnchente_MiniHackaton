"""Barra de conexão com o ESP32."""

from __future__ import annotations

import re

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .. import config
from ..domain.models import ConnectionStatus

_IPV4 = re.compile(
    r"^(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)(\.(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)){3}$"
)
_NUMERIC_LIKE = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")
_HOSTNAME = re.compile(
    r"^(?=.{1,253}$)[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$"
)

_STATUS_COLORS = {
    ConnectionStatus.DISCONNECTED: "#7f8c8d",
    ConnectionStatus.CONNECTING: "#b7950b",
    ConnectionStatus.CONNECTED: "#1e8449",
    ConnectionStatus.RECONNECTING: "#b9770e",
    ConnectionStatus.ERROR: "#c0392b",
}

_STATUS_TEXT = {
    ConnectionStatus.DISCONNECTED: "Desconectado",
    ConnectionStatus.CONNECTING: "Conectando…",
    ConnectionStatus.CONNECTED: "Conectado",
    ConnectionStatus.RECONNECTING: "Reconectando…",
    ConnectionStatus.ERROR: "Erro",
}

_ACTIVE_STATES = (
    ConnectionStatus.CONNECTING,
    ConnectionStatus.CONNECTED,
    ConnectionStatus.RECONNECTING,
)


def is_valid_host(text: str) -> bool:
    """Aceita IPv4 válido ou hostname."""
    value = text.strip()
    if not value:
        return False
    if _IPV4.fullmatch(value):
        return True
    if _NUMERIC_LIKE.fullmatch(value):
        return False
    return _HOSTNAME.fullmatch(value) is not None


class ConnectionBar(QWidget):
    """IP, porta, botão de conexão e estado do enlace."""

    connect_requested = Signal(str, int)
    disconnect_requested = Signal()

    def __init__(self, default_port: int = 1024, parent: QWidget | None = None) -> None:
        """Monta os controles e inicia o timer de frescor."""
        super().__init__(parent)

        self._status = ConnectionStatus.DISCONNECTED
        self._last_sample_ms = 0

        self._ip = QLineEdit()
        self._ip.setPlaceholderText("192.168.0.10")
        self._ip.setToolTip("Endereço IPv4 ou hostname do ESP32.")

        self._port = QSpinBox()
        self._port.setRange(1, 65535)
        self._port.setValue(int(default_port))

        self._button = QPushButton("Conectar")

        self._dot = QLabel()
        self._dot.setFixedSize(12, 12)

        self._status_label = QLabel()
        self._status_label.setWordWrap(True)

        self._fresh = QLabel("sem coletas nesta sessão")

        row = QHBoxLayout()
        row.addWidget(QLabel("IP:"))
        row.addWidget(self._ip, 1)
        row.addWidget(QLabel("Porta:"))
        row.addWidget(self._port)
        row.addWidget(self._button)

        status_row = QHBoxLayout()
        status_row.addWidget(self._dot)
        status_row.addWidget(self._status_label, 1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(row)
        layout.addLayout(status_row)
        layout.addWidget(self._fresh)

        self._ip.textChanged.connect(self._refresh_enabled)
        self._ip.returnPressed.connect(self._on_clicked)
        self._button.clicked.connect(self._on_clicked)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(500)

        self.set_status(ConnectionStatus.DISCONNECTED.value, "")

    def set_status(self, status_value: str, detail: str) -> None:
        """Atualiza cor, texto do botão e mensagem do estado do enlace."""
        try:
            status = ConnectionStatus(status_value)
        except ValueError:
            status = ConnectionStatus.ERROR

        self._status = status
        text = _STATUS_TEXT[status]
        self._status_label.setText(f"{text} — {detail}" if detail else text)
        self._dot.setStyleSheet(
            "background-color: %s; border-radius: 6px;" % _STATUS_COLORS[status]
        )
        active = status in _ACTIVE_STATES
        self._button.setText("Desconectar" if active else "Conectar")
        self._refresh_enabled()

    def set_port(self, port: int) -> None:
        """Ajusta a porta exibida sem emitir sinais."""
        self._port.blockSignals(True)
        self._port.setValue(int(port))
        self._port.blockSignals(False)

    def port(self) -> int:
        """Porta atualmente selecionada na barra."""
        return self._port.value()

    def set_last_sample_ms(self, value: int) -> None:
        """Registra a chegada do último lote para o contador de frescor."""
        self._last_sample_ms = int(value)

    def _refresh_enabled(self) -> None:
        """Habilita o botão conforme o estado e a validade do endereço."""
        active = self._status in _ACTIVE_STATES
        self._button.setEnabled(active or is_valid_host(self._ip.text()))

    def _on_clicked(self) -> None:
        """Conecta ou desconecta conforme o estado atual do enlace."""
        if self._status in _ACTIVE_STATES:
            self.disconnect_requested.emit()
            return
        address = self._ip.text().strip()
        if not is_valid_host(address):
            return
        self.connect_requested.emit(address, self._port.value())

    def _tick(self) -> None:
        """Atualiza o texto com a idade da última coleta."""
        if self._last_sample_ms <= 0:
            self._fresh.setText("sem coletas nesta sessão")
            return

        age_ms = max(0, config.now_ms() - self._last_sample_ms)
        seconds = age_ms / 1000.0
        if self._status is ConnectionStatus.CONNECTED and age_ms > config.IDLE_WARNING_MS:
            self._fresh.setText(f"conectado, sem dados ({seconds:.0f} s)")
        else:
            self._fresh.setText(
                f"última coleta há {seconds:.1f} s".replace(".", ",")
            )
