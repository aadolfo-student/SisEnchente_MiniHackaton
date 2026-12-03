"""Inferência do instante de cada coleta."""

from __future__ import annotations

from ..domain.models import TimestampMode


class SampleClock:
    """Converte amostras recebidas em epoch ms conforme o modo configurado."""

    def __init__(self, mode: TimestampMode = TimestampMode.INDEX, interval_ms: int = 500) -> None:
        self._mode = mode
        self._interval_ms = interval_ms
        self._t0_ms = 0
        self._seq = 0
        self._last_ms: int | None = None

    @property
    def seq(self) -> int:
        return self._seq

    def reset(self, t0_ms: int) -> None:
        self._t0_ms = int(t0_ms)
        self._seq = 0
        self._last_ms = None

    def reconfigure(self, mode: TimestampMode, interval_ms: int) -> None:
        self._mode = mode
        self._interval_ms = int(interval_ms)

    def next_batch(self, count: int, received_at_ms: int) -> list[tuple[int, int]]:
        """Devolve (seq, sample_time_ms) para as `count` amostras do lote."""
        stamps: list[tuple[int, int]] = []

        for index in range(count):
            if self._mode is TimestampMode.INDEX:
                sample_ms = self._t0_ms + self._seq * self._interval_ms
            else:
                sample_ms = received_at_ms - (count - 1 - index) * self._interval_ms

            if self._last_ms is not None and sample_ms <= self._last_ms:
                sample_ms = self._last_ms + 1

            stamps.append((self._seq, sample_ms))
            self._last_ms = sample_ms
            self._seq += 1

        return stamps
