from __future__ import annotations

from src.monitor.infra.parser import FrameReader


def firmware_frame(values: list[int], trailing_comma: bool = True) -> bytes:
    """Monta um frame no formato antigo, com vírgula final opcional."""
    parts = ["[\n"]
    for index, value in enumerate(values):
        parts.append('{\n  "ultrassom": %d\n}' % value)
        if trailing_comma or index < len(values) - 1:
            parts.append(",")
        parts.append("\n")
    parts.append("]\n")
    return "".join(parts).encode("utf-8")


def test_single_record_with_trailing_comma():
    reader = FrameReader()
    assert reader.feed(firmware_frame([37])) == [[37.0]]


def test_multiple_records():
    reader = FrameReader()
    assert reader.feed(firmware_frame([37, 36, 35])) == [[37.0, 36.0, 35.0]]


def test_strict_json_without_trailing_comma():
    reader = FrameReader()
    assert reader.feed(firmware_frame([10, 20], trailing_comma=False)) == [[10.0, 20.0]]


def test_split_byte_by_byte():
    reader = FrameReader()
    frames: list[list[float]] = []
    for byte in firmware_frame([12, 34]):
        frames.extend(reader.feed(bytes([byte])))
    assert frames == [[12.0, 34.0]]


def test_two_frames_in_single_feed():
    reader = FrameReader()
    data = firmware_frame([1, 2]) + firmware_frame([3])
    assert reader.feed(data) == [[1.0, 2.0], [3.0]]


def test_garbage_prefix_is_ignored():
    reader = FrameReader()
    assert reader.feed(b"lixo\n" + firmware_frame([5])) == [[5.0]]


def test_empty_array():
    reader = FrameReader()
    assert reader.feed(b"[\n\n]\n") == [[]]


def test_brackets_inside_strings_do_not_confuse_framer():
    reader = FrameReader()
    payload = b'[{"ultrassom": 12, "nota": "a]b[ "}]\n'
    assert reader.feed(payload) == [[12.0]]


def test_malformed_json_is_skipped():
    reader = FrameReader()
    assert reader.feed(b'[{"ultrassom": }]\n') == []
    assert reader.feed(firmware_frame([7])) == [[7.0]]


def test_reset_discards_partial_frame():
    reader = FrameReader()
    assert reader.feed(b'[\n{"ultrassom": 1') == []
    reader.reset()
    assert reader.feed(firmware_frame([2])) == [[2.0]]


def test_oversized_buffer_is_cleared():
    reader = FrameReader(max_buffer=32)
    assert reader.feed(b"[" + b" " * 64) == []
    assert reader.feed(firmware_frame([9])) == [[9.0]]


def test_non_numeric_values_are_ignored():
    reader = FrameReader()
    payload = b'[{"ultrassom": 12}, {"outra": 1}, {"ultrassom": "x"}]\n'
    assert reader.feed(payload) == [[12.0]]
