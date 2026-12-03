from __future__ import annotations

import json
import random
from pathlib import Path

import pytest

from src.monitor.infra.parser import FrameReader
from tools import sim_esp


def test_legacy_frame_keeps_trailing_comma():
    frame = sim_esp.frame_bytes([1.0, 2.0], compat="legacy").decode("utf-8")
    assert '"ultrassom": 2\n},\n]' in frame


def test_json_frame_is_valid_json():
    frame = sim_esp.frame_bytes([1.0, 2.5], compat="json")
    assert json.loads(frame.decode("utf-8")) == [{"ultrassom": 1}, {"ultrassom": 2.5}]


def test_default_frame_is_valid_json():
    frame = sim_esp.frame_bytes([1.0, 2.5])
    assert json.loads(frame.decode("utf-8")) == [{"ultrassom": 1}, {"ultrassom": 2.5}]


def test_client_parser_accepts_both_formats():
    for compat in ("json", "legacy"):
        reader = FrameReader()
        assert reader.feed(sim_esp.frame_bytes([1.0, 2.5], compat)) == [[1.0, 2.5]]


def test_value_source_hold():
    source = sim_esp.ValueSource([1.0, 2.0], "hold")
    assert [source.next_value() for _ in range(4)] == [1.0, 2.0, 2.0, 2.0]


def test_value_source_stop():
    source = sim_esp.ValueSource([1.0], "stop")
    assert source.next_value() == 1.0
    assert source.next_value() is None


def test_value_source_loop():
    source = sim_esp.ValueSource([1.0, 2.0], "loop")
    assert [source.next_value() for _ in range(5)] == [1.0, 2.0, 1.0, 2.0, 1.0]


def test_load_values_from_plain_list(tmp_path):
    path = tmp_path / "values.json"
    path.write_text("[40, 39.5, 39]", encoding="utf-8")

    replay = sim_esp.load_values(path)
    assert replay.values == [40.0, 39.5, 39.0]
    assert replay.interval_ms == sim_esp.DEFAULT_INTERVAL_MS
    assert replay.on_end == "hold"


def test_load_values_with_metadata(tmp_path):
    path = tmp_path / "values.json"
    path.write_text(
        json.dumps({"values": [1, 2], "interval_ms": 250, "flush_ms": 1000, "on_end": "loop"}),
        encoding="utf-8",
    )

    replay = sim_esp.load_values(path)
    assert replay.interval_ms == 250
    assert replay.flush_ms == 1000
    assert replay.on_end == "loop"


def test_load_values_rejects_missing_values(tmp_path):
    path = tmp_path / "values.json"
    path.write_text(json.dumps({"nope": [1]}), encoding="utf-8")

    with pytest.raises(SystemExit):
        sim_esp.load_values(path)


def test_load_values_rejects_non_numeric(tmp_path):
    path = tmp_path / "values.json"
    path.write_text(json.dumps([1, "dois"]), encoding="utf-8")

    with pytest.raises(SystemExit):
        sim_esp.load_values(path)


def test_flood_scenario_decreases_distance():
    source = sim_esp.ScenarioSource("enchente", 3.2, 0.5, random.Random(1))
    first = source.next_value()
    last = [source.next_value() for _ in range(20)][-1]
    assert first is not None and last is not None
    assert last < first


def test_drought_scenario_increases_distance():
    source = sim_esp.ScenarioSource("seca", 0.65, 0.5, random.Random(1))
    first = source.next_value()
    last = [source.next_value() for _ in range(20)][-1]
    assert first is not None and last is not None
    assert last > first


def test_examples_load():
    root = Path(__file__).resolve().parents[1]
    for name in ("enchente.json", "seca.json", "normal.json"):
        replay = sim_esp.load_values(root / "examples" / name)
        assert len(replay.values) == 21
