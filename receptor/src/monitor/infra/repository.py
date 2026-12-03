"""Persistência em SQLite: sessões, amostras, predições e parâmetros."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from pathlib import Path

from ..config import now_ms
from ..domain.models import (
    Evaluation,
    HydroParams,
    Sample,
    TimestampMode,
)

SCHEMA_VERSION = 1

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS connection (
    id            INTEGER PRIMARY KEY,
    esp_ip        TEXT    NOT NULL,
    port          INTEGER NOT NULL,
    started_at_ms INTEGER NOT NULL,
    ended_at_ms   INTEGER,
    end_reason    TEXT,
    time_mode     TEXT    NOT NULL DEFAULT 'index'
                  CHECK (time_mode IN ('batch', 'index'))
);

CREATE TABLE IF NOT EXISTS sample (
    id              INTEGER PRIMARY KEY,
    connection_id   INTEGER NOT NULL REFERENCES connection(id) ON DELETE CASCADE,
    seq             INTEGER NOT NULL,
    batch_seq       INTEGER NOT NULL,
    sample_time_ms  INTEGER NOT NULL,
    received_at_ms  INTEGER NOT NULL,
    distance_cm     REAL    NOT NULL,
    is_outlier      INTEGER NOT NULL DEFAULT 0 CHECK (is_outlier IN (0, 1)),
    payload_json    TEXT    NOT NULL DEFAULT '{}',
    UNIQUE (connection_id, seq)
);

CREATE INDEX IF NOT EXISTS idx_sample_time ON sample (sample_time_ms);
CREATE INDEX IF NOT EXISTS idx_sample_conn ON sample (connection_id, id);
CREATE INDEX IF NOT EXISTS idx_sample_batch ON sample (connection_id, batch_seq);

CREATE TABLE IF NOT EXISTS prediction (
    id              INTEGER PRIMARY KEY,
    connection_id   INTEGER NOT NULL REFERENCES connection(id) ON DELETE CASCADE,
    last_sample_id  INTEGER NOT NULL REFERENCES sample(id) ON DELETE CASCADE,
    evaluated_at_ms INTEGER NOT NULL,
    state           TEXT    NOT NULL
                    CHECK (state IN ('enchente', 'seca', 'normal', 'indeterminado')),
    rise_rate_cm_min REAL   NOT NULL,
    distance_cm      REAL   NOT NULL,
    window_samples   INTEGER NOT NULL,
    params_json      TEXT   NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_prediction_conn ON prediction (connection_id, id);

CREATE TABLE IF NOT EXISTS settings (
    key           TEXT PRIMARY KEY,
    value         TEXT NOT NULL,
    updated_at_ms INTEGER NOT NULL
);
"""


def params_to_dict(params: HydroParams) -> dict[str, str | int | float]:
    """Serializa os parâmetros para a tabela `settings`."""
    return {
        "flood_rise_cm_min": float(params.flood_rise_cm_min),
        "flood_distance_cm": float(params.flood_distance_cm),
        "drought_fall_cm_min": float(params.drought_fall_cm_min),
        "drought_distance_cm": float(params.drought_distance_cm),
        "eval_window_s": float(params.eval_window_s),
        "sample_interval_ms": int(params.sample_interval_ms),
        "min_samples": int(params.min_samples),
        "max_distance_cm": float(params.max_distance_cm),
        "chart_window": int(params.chart_window),
        "esp_port": int(params.esp_port),
        "timestamp_mode": params.timestamp_mode.value,
    }


def params_to_json(params: HydroParams) -> str:
    """Snapshot dos parâmetros gravado junto de cada predição."""
    return json.dumps(params_to_dict(params), ensure_ascii=False, sort_keys=True)


def params_from_mapping(values: Mapping[str, str]) -> HydroParams:
    """Reconstrói os parâmetros a partir da tabela `settings`."""
    defaults = HydroParams()

    def as_float(key: str, default: float) -> float:
        try:
            return float(values[key])
        except (KeyError, TypeError, ValueError):
            return float(default)

    def as_int(key: str, default: int) -> int:
        try:
            return int(float(values[key]))
        except (KeyError, TypeError, ValueError):
            return int(default)

    try:
        mode = TimestampMode(values.get("timestamp_mode", defaults.timestamp_mode.value))
    except ValueError:
        mode = defaults.timestamp_mode

    return HydroParams(
        flood_rise_cm_min=as_float("flood_rise_cm_min", defaults.flood_rise_cm_min),
        flood_distance_cm=as_float("flood_distance_cm", defaults.flood_distance_cm),
        drought_fall_cm_min=as_float("drought_fall_cm_min", defaults.drought_fall_cm_min),
        drought_distance_cm=as_float("drought_distance_cm", defaults.drought_distance_cm),
        eval_window_s=as_float("eval_window_s", defaults.eval_window_s),
        sample_interval_ms=as_int("sample_interval_ms", defaults.sample_interval_ms),
        min_samples=as_int("min_samples", defaults.min_samples),
        max_distance_cm=as_float("max_distance_cm", defaults.max_distance_cm),
        chart_window=as_int("chart_window", defaults.chart_window),
        esp_port=as_int("esp_port", defaults.esp_port),
        timestamp_mode=mode,
    )


class Repository:
    """Acesso ao banco SQLite da aplicação."""

    def __init__(self, db_path: str | Path) -> None:
        """Abre (ou cria) o banco, aplica PRAGMAs e roda as migrações."""
        self._path = Path(db_path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self._path))
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.execute("PRAGMA synchronous = NORMAL")
        self._migrate()

    @property
    def path(self) -> Path:
        """Caminho do arquivo SQLite em uso."""
        return self._path

    def close(self) -> None:
        """Fecha a conexão com o banco."""
        self._conn.close()

    def _migrate(self) -> None:
        """Cria o schema e atualiza ``schema_version`` de forma idempotente."""
        self._conn.executescript(SCHEMA_SQL)
        row = self._conn.execute("SELECT version FROM schema_version").fetchone()
        if row is None:
            self._conn.execute(
                "INSERT INTO schema_version (version) VALUES (?)", (SCHEMA_VERSION,)
            )
        elif int(row["version"]) < SCHEMA_VERSION:
            self._conn.execute(
                "UPDATE schema_version SET version = ?", (SCHEMA_VERSION,)
            )
        self._conn.commit()
        self._ensure_default_settings()

    def _ensure_default_settings(self) -> None:
        """Semeia os parâmetros ausentes sem sobrescrever valores do usuário."""
        defaults = params_to_dict(HydroParams())
        stamp = now_ms()
        with self._conn:
            for key, value in defaults.items():
                self._conn.execute(
                    "INSERT OR IGNORE INTO settings (key, value, updated_at_ms)"
                    " VALUES (?, ?, ?)",
                    (key, str(value), stamp),
                )

    def load_params(self) -> HydroParams:
        """Lê os parâmetros gravados, completando chaves ausentes com defaults."""
        rows = self._conn.execute("SELECT key, value FROM settings").fetchall()
        return params_from_mapping({row["key"]: row["value"] for row in rows})

    def save_params(self, params: HydroParams) -> None:
        """Grava (upsert) todos os parâmetros em uma única transação."""
        stamp = now_ms()
        with self._conn:
            for key, value in params_to_dict(params).items():
                self._conn.execute(
                    "INSERT INTO settings (key, value, updated_at_ms) VALUES (?, ?, ?)"
                    " ON CONFLICT(key) DO UPDATE SET value = excluded.value,"
                    " updated_at_ms = excluded.updated_at_ms",
                    (key, str(value), stamp),
                )

    def start_connection(
        self, esp_ip: str, port: int, started_at_ms: int, time_mode: TimestampMode
    ) -> int:
        """Registra o início de uma sessão e devolve o id gerado."""
        with self._conn:
            cursor = self._conn.execute(
                "INSERT INTO connection (esp_ip, port, started_at_ms, time_mode)"
                " VALUES (?, ?, ?, ?)",
                (esp_ip, int(port), int(started_at_ms), time_mode.value),
            )
        return int(cursor.lastrowid)

    def finish_connection(self, connection_id: int, ended_at_ms: int, reason: str) -> None:
        """Marca a sessão como encerrada; não sobrescreve um fim já gravado."""
        with self._conn:
            self._conn.execute(
                "UPDATE connection SET ended_at_ms = ?, end_reason = ?"
                " WHERE id = ? AND ended_at_ms IS NULL",
                (int(ended_at_ms), reason, int(connection_id)),
            )

    def insert_batch(self, samples: list[Sample]) -> None:
        """Insere um lote de amostras em uma única transação."""
        rows = [
            (
                sample.connection_id,
                sample.seq,
                sample.batch_seq,
                sample.sample_time_ms,
                sample.received_at_ms,
                sample.distance_cm,
                int(sample.is_outlier),
                sample.payload_json,
            )
            for sample in samples
        ]
        if not rows:
            return
        with self._conn:
            self._conn.executemany(
                "INSERT INTO sample (connection_id, seq, batch_seq, sample_time_ms,"
                " received_at_ms, distance_cm, is_outlier, payload_json)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                rows,
            )

    def latest_connection_id(self) -> int | None:
        """Id da sessão mais recente, ou ``None`` se o banco está vazio."""
        row = self._conn.execute(
            "SELECT id FROM connection ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return int(row["id"]) if row is not None else None

    def last_sample_id(self, connection_id: int) -> int | None:
        """Id da última amostra gravada na sessão, ou ``None``."""
        row = self._conn.execute(
            "SELECT id FROM sample WHERE connection_id = ? ORDER BY id DESC LIMIT 1",
            (int(connection_id),),
        ).fetchone()
        return int(row["id"]) if row is not None else None

    def samples_since(self, connection_id: int, since_ms: int) -> list[Sample]:
        """Amostras da sessão com tempo inferido ``>= since_ms``, em ordem."""
        rows = self._conn.execute(
            "SELECT * FROM sample WHERE connection_id = ? AND sample_time_ms >= ?"
            " ORDER BY sample_time_ms ASC, id ASC",
            (int(connection_id), int(since_ms)),
        ).fetchall()
        return [self._row_to_sample(row) for row in rows]

    def last_samples(self, limit: int = 30, connection_id: int | None = None) -> list[Sample]:
        """Últimas ``limit`` amostras em ordem cronológica.

        Sem ``connection_id``, usa a sessão mais recente.
        """
        target = self.latest_connection_id() if connection_id is None else connection_id
        if target is None:
            return []
        rows = self._conn.execute(
            "SELECT * FROM sample WHERE connection_id = ? ORDER BY id DESC LIMIT ?",
            (int(target), int(limit)),
        ).fetchall()
        return [self._row_to_sample(row) for row in reversed(rows)]

    def record_prediction(
        self,
        connection_id: int,
        last_sample_id: int,
        evaluation: Evaluation,
        params: HydroParams,
    ) -> None:
        """Grava a predição junto de um snapshot dos parâmetros usados."""
        with self._conn:
            self._conn.execute(
                "INSERT INTO prediction (connection_id, last_sample_id, evaluated_at_ms,"
                " state, rise_rate_cm_min, distance_cm, window_samples, params_json)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    int(connection_id),
                    int(last_sample_id),
                    now_ms(),
                    evaluation.state.value,
                    float(evaluation.rise_rate_cm_min),
                    float(evaluation.distance_cm),
                    int(evaluation.window_samples),
                    params_to_json(params),
                ),
            )

    @staticmethod
    def _row_to_sample(row: sqlite3.Row) -> Sample:
        """Converte uma linha da tabela ``sample`` em ``Sample``."""
        return Sample(
            connection_id=int(row["connection_id"]),
            seq=int(row["seq"]),
            batch_seq=int(row["batch_seq"]),
            distance_cm=float(row["distance_cm"]),
            sample_time_ms=int(row["sample_time_ms"]),
            received_at_ms=int(row["received_at_ms"]),
            is_outlier=bool(row["is_outlier"]),
            payload_json=str(row["payload_json"]),
        )
