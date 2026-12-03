"""Cliente TCP assíncrono (QTcpSocket) para o servidor do ESP32."""

from __future__ import annotations

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtNetwork import QAbstractSocket, QTcpSocket

from .. import config
from ..domain.models import ConnectionStatus
from .parser import FrameReader


class EspClient(QObject):
    """Enlace TCP com reconexão automática e entrega de lotes."""

    # epoch em ms excede o int de 32 bits do Qt: campos de tempo usam qint64.
    state_changed = Signal(str, str)
    session_started = Signal(str, int, "qint64")
    session_ended = Signal(str)
    frame_received = Signal(list, "qint64")

    def __init__(self, parent: QObject | None = None) -> None:
        """Configura o socket, os timers e o estado inicial do enlace."""
        super().__init__(parent)

        self._socket = QTcpSocket(self)
        self._socket.connected.connect(self._on_connected)
        self._socket.disconnected.connect(self._on_disconnected)
        self._socket.readyRead.connect(self._on_ready_read)
        self._socket.errorOccurred.connect(self._on_error)

        self._reader = FrameReader(config.MAX_FRAME_BUFFER)

        self._timeout_timer = QTimer(self)
        self._timeout_timer.setSingleShot(True)
        self._timeout_timer.timeout.connect(self._on_connect_timeout)

        self._retry_timer = QTimer(self)
        self._retry_timer.setSingleShot(True)
        self._retry_timer.timeout.connect(self._on_retry)

        self._ip = ""
        self._port = 0
        self._attempts = 0
        self._attempt_started_ms = 0
        self._user_stopped = True
        self._resetting = False
        self._session_active = False
        self._status = ConnectionStatus.DISCONNECTED

    @property
    def status(self) -> ConnectionStatus:
        """Estado atual do enlace TCP."""
        return self._status

    @property
    def is_active(self) -> bool:
        """Verdadeiro enquanto conecta, está conectado ou tentando reconectar."""
        return self._status in (
            ConnectionStatus.CONNECTING,
            ConnectionStatus.CONNECTED,
            ConnectionStatus.RECONNECTING,
        )

    def connect_to(self, ip: str, port: int) -> None:
        """Inicia a conexão e o ciclo de reconexão com ``ip:port``."""
        if self.is_active:
            return
        self._ip = ip.strip()
        self._port = int(port)
        self._user_stopped = False
        self._attempts = 0
        self._start_attempt()

    def disconnect_from_host(self) -> None:
        """Encerra a sessão atual e cancela tentativas de reconexão."""
        self._user_stopped = True
        self._retry_timer.stop()
        self._timeout_timer.stop()
        was_active = self._session_active
        self._session_active = False
        self._safe_abort()
        if was_active:
            self.session_ended.emit("desconectado pelo usuário")
        self._set_state(ConnectionStatus.DISCONNECTED, "")

    def _safe_abort(self) -> None:
        """Aborta o socket sem disparar os handlers de falha/desconexão."""
        self._resetting = True
        try:
            self._socket.abort()
        finally:
            self._resetting = False

    def _start_attempt(self) -> None:
        """Inicia uma tentativa de conexão e arma o timeout de conexão."""
        self._reader.reset()
        self._session_active = False
        self._safe_abort()

        status = (
            ConnectionStatus.CONNECTING
            if self._attempts == 0
            else ConnectionStatus.RECONNECTING
        )
        self._set_state(status, "")
        self._attempt_started_ms = config.now_ms()
        self._socket.connectToHost(self._ip, self._port)
        self._timeout_timer.start(config.CONNECT_TIMEOUT_MS)

    def _on_connected(self) -> None:
        """Abre a sessão e emite ``session_started`` com o ``t0`` em ms."""
        if self._resetting:
            return
        self._timeout_timer.stop()
        self._attempts = 0
        self._session_active = True
        self._reader.reset()
        self._set_state(ConnectionStatus.CONNECTED, "")
        self.session_started.emit(self._ip, self._port, config.now_ms())

    def _on_ready_read(self) -> None:
        """Alimenta o framer com o que chegou e emite cada lote completo."""
        data = bytes(self._socket.readAll().data())
        if not data:
            return
        for distances in self._reader.feed(data):
            self.frame_received.emit(distances, config.now_ms())

    def _on_disconnected(self) -> None:
        """Fecha a sessão (se houver) e agenda nova tentativa."""
        if self._resetting:
            return
        self._timeout_timer.stop()
        was_active = self._session_active
        self._session_active = False

        if self._user_stopped:
            self._set_state(ConnectionStatus.DISCONNECTED, "")
            return

        if was_active:
            self.session_ended.emit("conexão perdida")
        self._schedule_retry("conexão perdida")

    def _on_error(self, _error: QAbstractSocket.SocketError) -> None:
        """Agenda reconexão quando a falha ocorre fora de uma sessão ativa."""
        if self._resetting or self._session_active:
            return
        if self._retry_timer.isActive():
            return
        self._timeout_timer.stop()
        detail = self._socket.errorString() or "erro de socket"
        self._schedule_retry(detail)

    def _on_connect_timeout(self) -> None:
        """Aborta a tentativa que não conectou dentro do prazo configurado."""
        if self._socket.state() == QAbstractSocket.SocketState.ConnectedState:
            return
        if self._retry_timer.isActive():
            return
        if config.now_ms() - self._attempt_started_ms < config.CONNECT_TIMEOUT_MS - 100:
            return
        self._safe_abort()
        self._schedule_retry("tempo esgotado ao conectar")

    def _schedule_retry(self, reason: str) -> None:
        """Agenda a próxima tentativa respeitando o limite de tentativas."""
        if self._user_stopped or self._retry_timer.isActive():
            return

        self._attempts += 1
        if (
            config.RECONNECT_MAX_ATTEMPTS
            and self._attempts > config.RECONNECT_MAX_ATTEMPTS
        ):
            self._set_state(ConnectionStatus.ERROR, reason)
            return

        self._set_state(ConnectionStatus.RECONNECTING, reason)
        self._retry_timer.start(config.RECONNECT_INTERVAL_MS)

    def _on_retry(self) -> None:
        """Executa a tentativa de conexão previamente agendada."""
        if self._user_stopped:
            return
        self._start_attempt()

    def _set_state(self, status: ConnectionStatus, detail: str) -> None:
        """Atualiza o estado interno e notifica os ouvintes."""
        self._status = status
        self.state_changed.emit(status.value, detail)
