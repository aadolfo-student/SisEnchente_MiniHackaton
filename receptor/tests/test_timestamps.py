from __future__ import annotations

from src.monitor.domain.models import TimestampMode
from src.monitor.infra.timestamps import SampleClock


def test_index_mode_spacing():
    clock = SampleClock(TimestampMode.INDEX, 500)
    clock.reset(1_000_000)
    stamps = clock.next_batch(3, 1_003_000)
    assert stamps == [(0, 1_000_000), (1, 1_000_500), (2, 1_001_000)]


def test_index_mode_continues_across_batches():
    clock = SampleClock(TimestampMode.INDEX, 500)
    clock.reset(0)
    clock.next_batch(2, 3_000)
    stamps = clock.next_batch(2, 6_000)
    assert stamps == [(2, 1_000), (3, 1_500)]


def test_batch_mode_anchors_last_sample():
    clock = SampleClock(TimestampMode.BATCH, 500)
    clock.reset(0)
    stamps = clock.next_batch(3, 10_000)
    assert stamps == [(0, 9_000), (1, 9_500), (2, 10_000)]


def test_batch_mode_is_monotonic():
    clock = SampleClock(TimestampMode.BATCH, 500)
    clock.reset(0)
    clock.next_batch(3, 10_000)
    stamps = clock.next_batch(2, 10_100)
    assert stamps == [(3, 10_001), (4, 10_100)]


def test_custom_interval():
    clock = SampleClock(TimestampMode.INDEX, 250)
    clock.reset(0)
    assert clock.next_batch(3, 0) == [(0, 0), (1, 250), (2, 500)]


def test_reset_restarts_sequence():
    clock = SampleClock(TimestampMode.INDEX, 500)
    clock.reset(0)
    clock.next_batch(2, 0)
    clock.reset(50_000)
    assert clock.next_batch(1, 50_000) == [(0, 50_000)]


def test_reconfigure_keeps_sequence():
    clock = SampleClock(TimestampMode.INDEX, 500)
    clock.reset(0)
    clock.next_batch(1, 0)
    clock.reconfigure(TimestampMode.BATCH, 500)
    assert clock.next_batch(1, 5_000) == [(1, 5_000)]
