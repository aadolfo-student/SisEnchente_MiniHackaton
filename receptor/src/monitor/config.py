"""Constantes e caminhos da aplicação."""

from __future__ import annotations

import os
import time
from pathlib import Path

APP_NAME = "Monitor de Enchentes e Secas"

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "monitor.db"

DEFAULT_PORT = 1024

CONNECT_TIMEOUT_MS = 3000
RECONNECT_INTERVAL_MS = 3000
RECONNECT_MAX_ATTEMPTS = 0
FLUSH_PERIOD_MS = 3000
IDLE_WARNING_MS = 10000
MAX_FRAME_BUFFER = 65536
WARMUP_MS = 2000


def now_ms() -> int:
    """Instante atual em epoch milissegundos."""
    return int(time.time() * 1000)


def default_db_path() -> Path:
    """Caminho do banco, respeitando MONITOR_DB quando definida."""
    env_value = os.environ.get("MONITOR_DB", "").strip()
    return Path(env_value).expanduser() if env_value else DEFAULT_DB_PATH
