"""Framer incremental dos arrays JSON enviados pelo ESP32."""

from __future__ import annotations

import json
import logging
import re

_LOGGER = logging.getLogger(__name__)

_TRAILING_COMMA = re.compile(r",\s*([\]}])")


class FrameReader:
    """Converte o stream TCP em lotes de distâncias."""

    def __init__(self, max_buffer: int = 65536) -> None:
        """Inicializa o leitor com o limite de buffer informado (bytes)."""
        self._max_buffer = max_buffer
        self._text = ""
        self._warned_trailing = False

    def reset(self) -> None:
        """Descarta dados parciais; use ao encerrar/trocar a conexão."""
        self._text = ""
        self._warned_trailing = False

    def feed(self, data: bytes) -> list[list[float]]:
        """Consome bytes do socket e devolve todos os lotes já completos."""
        if data:
            self._text += data.decode("utf-8", errors="replace")

        frames: list[list[float]] = []
        while True:
            start = self._text.find("[")
            if start < 0:
                if len(self._text) >= self._max_buffer:
                    _LOGGER.warning("buffer sem '[' excedeu o limite; descartando")
                    self._text = ""
                return frames

            if start:
                self._text = self._text[start:]

            end = self._find_frame_end(self._text)
            if end < 0:
                if len(self._text) > self._max_buffer:
                    _LOGGER.warning("frame maior que o limite; descartado")
                    self._text = ""
                return frames

            raw = self._text[: end + 1]
            self._text = self._text[end + 1 :]

            values = self._decode(raw)
            if values is not None:
                frames.append(values)

    @staticmethod
    def _find_frame_end(text: str) -> int:
        """Índice do ``]`` que fecha o primeiro array, ou ``-1`` se incompleto."""
        depth = 0
        in_string = False
        escaped = False

        for index, char in enumerate(text):
            if in_string:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == '"':
                    in_string = False
                continue

            if char == '"':
                in_string = True
            elif char == "[":
                depth += 1
            elif char == "]":
                depth -= 1
                if depth == 0:
                    return index
                if depth < 0:
                    return -1

        return -1

    def _decode(self, raw: str) -> list[float] | None:
        """Valida um frame e devolve as distâncias; ``None`` se o JSON é inválido."""
        cleaned = _TRAILING_COMMA.sub(r"\1", raw)
        if cleaned != raw and not self._warned_trailing:
            _LOGGER.warning("vírgula final no lote; corrigindo (aviso único por sessão)")
            self._warned_trailing = True
        try:
            payload = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            _LOGGER.warning("frame JSON inválido (%s): %.120r", exc.msg, raw)
            return None

        if not isinstance(payload, list):
            _LOGGER.warning("frame não é uma lista JSON; ignorado")
            return None

        values: list[float] = []
        for item in payload:
            if not isinstance(item, dict):
                _LOGGER.warning("item do lote não é um objeto JSON; ignorado")
                continue
            value = item.get("ultrassom")
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                _LOGGER.warning("campo 'ultrassom' ausente ou não numérico; item ignorado")
                continue
            values.append(float(value))

        return values
