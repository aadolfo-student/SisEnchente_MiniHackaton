from __future__ import annotations

import json
import sqlite3

import pytest

from src.monitor.domain.models import (
    Evaluation,
    HydroParams,
    PredictionState,
    Sample,
    TimestampMode,
)
from src.monitor.infra.repository import Repository


@pytest.fixture()
def repo(tmp_path):
    """Abre um repositório temporário e o fecha ao final do teste."""
    repository = Repository(tmp_path / "monitor.db")
    yield repository
    repository.close()


def query(repository: Repository, sql: str, params: tuple = ()) -> list[tuple]:
    """Executa uma consulta em uma conexão separada, somente leitura."""
    raw = sqlite3.connect(str(repository.path))
    try:
        return raw.execute(sql, params).fetchall()
    finally:
        raw.close()


def make_sample(
    connection_id: int,
    seq: int,
    distance: float,
    time_ms: int,
    batch_seq: int = 1,
    outlier: bool = False,
) -> Sample:
    """Monta uma ``Sample`` com tempos e payload consistentes."""
    return Sample(
        connection_id=connection_id,
        seq=seq,
        batch_seq=batch_seq,
        distance_cm=distance,
        sample_time_ms=time_ms,
        received_at_ms=time_ms + 2_500,
        is_outlier=outlier,
        payload_json=json.dumps({"ultrassom": distance}),
    )


def test_migration_is_idempotent(tmp_path):
    path = tmp_path / "db.sqlite"
    first = Repository(path)
    first.close()

    second = Repository(path)
    assert second.load_params() == HydroParams()
    second.close()

    tables = {row[0] for row in query(second, "SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"connection", "sample", "prediction", "settings"} <= tables


def test_start_and_finish_connection(repo):
    connection_id = repo.start_connection("127.0.0.1", 1024, 1_000, TimestampMode.INDEX)
    assert connection_id == 1

    repo.finish_connection(connection_id, 2_000, "teste")
    rows = query(repo, "SELECT ended_at_ms, end_reason, time_mode FROM connection WHERE id = ?", (connection_id,))
    assert rows == [(2_000, "teste", "index")]


def test_insert_batch_and_read_back(repo):
    connection_id = repo.start_connection("127.0.0.1", 1024, 0, TimestampMode.INDEX)
    samples = [
        make_sample(connection_id, seq=index, distance=40.0 - index, time_ms=index * 500)
        for index in range(5)
    ]
    repo.insert_batch(samples)

    loaded = repo.last_samples(3)
    assert [sample.seq for sample in loaded] == [2, 3, 4]
    assert [sample.sample_time_ms for sample in loaded] == [1_000, 1_500, 2_000]
    assert repo.last_sample_id(connection_id) == 5

    window = repo.samples_since(connection_id, 1_500)
    assert [sample.seq for sample in window] == [3, 4]


def test_duplicate_sequence_is_rejected(repo):
    connection_id = repo.start_connection("127.0.0.1", 1024, 0, TimestampMode.INDEX)
    sample = make_sample(connection_id, seq=0, distance=10.0, time_ms=0)
    repo.insert_batch([sample])

    with pytest.raises(sqlite3.IntegrityError):
        repo.insert_batch([sample])


def test_params_round_trip(repo):
    params = HydroParams(
        flood_rise_cm_min=9.5,
        drought_distance_cm=31.0,
        chart_window=42,
        timestamp_mode=TimestampMode.BATCH,
    )
    repo.save_params(params)
    assert repo.load_params() == params


def test_record_prediction_with_params_snapshot(repo):
    connection_id = repo.start_connection("127.0.0.1", 1024, 0, TimestampMode.INDEX)
    repo.insert_batch([make_sample(connection_id, seq=0, distance=8.0, time_ms=10_000)])
    last_sample_id = repo.last_sample_id(connection_id)

    evaluation = Evaluation(
        PredictionState.FLOOD, 192.0, 8.0, 0, 10_000, 21, ("teste",)
    )
    repo.record_prediction(connection_id, last_sample_id, evaluation, HydroParams())

    rows = query(repo, "SELECT state, window_samples, params_json FROM prediction")
    assert len(rows) == 1
    state, window_samples, params_json = rows[0]
    assert state == "enchente"
    assert window_samples == 21
    snapshot = json.loads(params_json)
    assert snapshot["flood_rise_cm_min"] == 6.0
    assert snapshot["timestamp_mode"] == "index"
