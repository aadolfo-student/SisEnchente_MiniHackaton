"""Simulador TCP do ESP32 (servidor na porta 1024)."""

from __future__ import annotations

import argparse
import json
import math
import random
import select
import socket
import sys
import time
from dataclasses import dataclass
from pathlib import Path

DEFAULT_PORT = 1024
DEFAULT_INTERVAL_MS = 500
DEFAULT_FLUSH_MS = 3000
QUEUE_LIMIT = 16
WARN_MIN_CM = 0.0
WARN_MAX_CM = 450.0


@dataclass
class ReplayConfig:
    """Valores e ritmo de uma reprodução."""

    values: list[float]
    interval_ms: int = DEFAULT_INTERVAL_MS
    flush_ms: int = DEFAULT_FLUSH_MS
    on_end: str = "hold"


def load_values(path: Path) -> ReplayConfig:
    """Carrega a lista JSON de distâncias (aceita metadados)."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise SystemExit(f"erro ao ler {path}: {exc}") from exc

    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise SystemExit(
            f"JSON inválido em {path}: {exc.msg} (linha {exc.lineno})"
        ) from exc

    metadata: dict = {}
    if isinstance(payload, list):
        values = payload
    elif isinstance(payload, dict):
        metadata = payload
        values = payload.get("values")
        if values is None:
            raise SystemExit(f"{path}: objeto JSON precisa do campo 'values'")
    else:
        raise SystemExit(f"{path}: esperava uma lista ou um objeto JSON")

    if not isinstance(values, list) or not values:
        raise SystemExit(f"{path}: 'values' deve ser uma lista não vazia")

    try:
        interval_ms = int(metadata.get("interval_ms", DEFAULT_INTERVAL_MS))
        flush_ms = int(metadata.get("flush_ms", DEFAULT_FLUSH_MS))
    except (TypeError, ValueError) as exc:
        raise SystemExit(f"{path}: interval_ms/flush_ms inválidos") from exc

    on_end = str(metadata.get("on_end", "hold"))
    if interval_ms <= 0 or flush_ms <= 0:
        raise SystemExit(f"{path}: interval_ms e flush_ms devem ser positivos")
    if on_end not in ("hold", "loop", "stop"):
        raise SystemExit(f"{path}: on_end deve ser hold, loop ou stop")

    numbers: list[float] = []
    for index, item in enumerate(values):
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise SystemExit(f"{path}: item {index} não é numérico: {item!r}")
        value = float(item)
        if not math.isfinite(value):
            raise SystemExit(f"{path}: item {index} não é finito")
        if not WARN_MIN_CM <= value <= WARN_MAX_CM:
            print(
                f"aviso: item {index} fora de {WARN_MIN_CM:.0f}–{WARN_MAX_CM:.0f} cm: {value}",
                file=sys.stderr,
            )
        numbers.append(value)

    return ReplayConfig(numbers, interval_ms, flush_ms, on_end)


class ValueSource:
    """Fornece os valores de um replay conforme a política de fim."""

    def __init__(self, values: list[float], on_end: str = "hold") -> None:
        """Guarda uma cópia dos valores e a política de fim da lista."""
        self._values = list(values)
        self._on_end = on_end
        self._index = 0

    @property
    def consumed(self) -> int:
        """Quantos valores da lista já foram consumidos."""
        return self._index

    def next_value(self) -> float | None:
        """Próximo valor do replay, conforme a política de fim."""
        if self._index < len(self._values):
            value = self._values[self._index]
            self._index += 1
            return value

        if self._on_end == "hold":
            return self._values[-1]
        if self._on_end == "loop":
            self._index = 1
            return self._values[0]
        return None


class ScenarioSource:
    """Gera distâncias sintéticas para os cenários padrão."""

    def __init__(
        self,
        scenario: str,
        rate_cm_s: float,
        interval_s: float,
        rng: random.Random,
    ) -> None:
        """Configura cenário, taxa (cm/s), intervalo e gerador aleatório."""
        self._scenario = scenario
        self._rate = rate_cm_s
        self._interval_s = interval_s
        self._rng = rng
        self._index = 0

    @property
    def consumed(self) -> int:
        """Quantidade de amostras já geradas pelo cenário."""
        return self._index

    def next_value(self) -> float | None:
        """Gera a distância do próximo instante do cenário."""
        elapsed = self._index * self._interval_s
        self._index += 1

        if self._scenario == "parado":
            return 40.0
        if self._scenario == "ruido":
            return 40.0 + self._rng.uniform(-1.0, 1.0)
        if self._scenario == "normal":
            return 40.0 + self._rng.uniform(-0.5, 0.5)
        if self._scenario == "enchente":
            return max(4.0, 40.0 - self._rate * elapsed)
        return min(60.0, 2.0 + self._rate * elapsed)


def format_number(value: float) -> str:
    """Formata sem zeros à direita, usando inteiro quando possível."""
    if float(value).is_integer():
        return str(int(value))
    return f"{value:.3f}".rstrip("0").rstrip(".")


def frame_bytes(values: list[float], compat: str = "json") -> bytes:
    """Monta o lote em JSON; `legacy` reproduz a vírgula final do firmware antigo."""
    parts = ["[\n"]
    last = len(values) - 1

    for index, value in enumerate(values):
        parts.append('{\n  "ultrassom": ')
        parts.append(format_number(value))
        parts.append("\n}")
        if compat == "legacy" or index < last:
            parts.append(",")
        parts.append("\n")

    parts.append("]\n")
    return "".join(parts).encode("utf-8")


def _serve_client(
    conn: socket.socket,
    source: ValueSource | ScenarioSource,
    interval_s: float,
    flush_s: float,
    args: argparse.Namespace,
) -> None:
    """Amostra e envia lotes enquanto o cliente permanecer conectado."""
    pending: list[float] = []
    next_sample = time.monotonic()
    next_flush = next_sample + flush_s
    finished = False
    sent_batches = 0

    while True:
        now = time.monotonic()

        if not finished and now >= next_sample:
            value = source.next_value()
            if value is None:
                finished = True
            else:
                pending.append(value)
                if len(pending) > QUEUE_LIMIT:
                    pending.pop(0)
            next_sample += interval_s
            if next_sample < now:
                next_sample = now + interval_s

        if now >= next_flush:
            conn.sendall(frame_bytes(pending, args.compat))
            sent_batches += 1
            if not args.quiet:
                if pending:
                    print(
                        f"lote {sent_batches}: {len(pending)} amostras"
                        f" ({pending[0]:g} … {pending[-1]:g})"
                    )
                else:
                    print(f"lote {sent_batches}: vazio")
            pending.clear()
            next_flush += flush_s
            if next_flush < now:
                next_flush = now + flush_s
            if finished:
                break

        timeout = max(0.0, min(next_sample, next_flush) - time.monotonic())
        readable, _, _ = select.select([conn], [], [], min(timeout, 0.05))
        if readable:
            if not conn.recv(1024):
                raise ConnectionError("cliente desconectou")

    if not args.quiet:
        print(f"replay concluído ({source.consumed} valores consumidos)")


def serve(
    interval_ms: int,
    flush_ms: int,
    source_factory,
    args: argparse.Namespace,
) -> int:
    """Abre o servidor e atende um cliente por vez."""
    interval_s = interval_ms / 1000.0
    flush_s = flush_ms / 1000.0

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        server.bind((args.host, args.port))
        server.listen(1)
    except OSError as exc:
        print(f"erro ao abrir {args.host}:{args.port}: {exc}", file=sys.stderr)
        return 1

    print(
        f"simulador ouvindo em {args.host}:{args.port}"
        f" (compat={args.compat}, aguardando cliente)"
    )
    try:
        while True:
            conn, addr = server.accept()
            print(f"cliente conectado: {addr[0]}:{addr[1]}")
            try:
                _serve_client(conn, source_factory(), interval_s, flush_s, args)
            except OSError as exc:
                print(f"conexão encerrada: {exc}", file=sys.stderr)
            finally:
                conn.close()
                print("aguardando novo cliente")
    except KeyboardInterrupt:
        print("\nencerrando")
    finally:
        server.close()

    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Lê e valida os argumentos de linha de comando."""
    parser = argparse.ArgumentParser(
        description="Simulador TCP do ESP32 (servidor de amostras)."
    )
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--interval", type=int, default=None, help="intervalo de amostragem (ms)")
    parser.add_argument("--flush", type=int, default=None, help="intervalo de envio do lote (ms)")
    parser.add_argument(
        "--scenario",
        choices=("normal", "enchente", "seca", "ruido", "parado"),
        default=None,
    )
    parser.add_argument("--rate", type=float, default=None, help="variação em cm/s (cenários)")
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument(
        "--values-file",
        "--file",
        dest="values_file",
        type=Path,
        default=None,
        help="lista JSON de distâncias a reproduzir",
    )
    parser.add_argument("--on-end", choices=("hold", "loop", "stop"), default=None)
    parser.add_argument(
        "--compat",
        choices=("json", "legacy"),
        default="json",
        help="json (padrão) envia JSON válido; legacy reproduz a vírgula final antiga",
    )
    parser.add_argument("--quiet", action="store_true")

    args = parser.parse_args(argv)

    if not 1 <= args.port <= 65535:
        parser.error("--port deve estar entre 1 e 65535")
    if args.values_file is not None and args.scenario is not None:
        parser.error("--values-file e --scenario são mutuamente exclusivos")
    if args.values_file is None and args.scenario is None:
        parser.error("informe --values-file ou --scenario")
    if args.interval is not None and args.interval <= 0:
        parser.error("--interval deve ser positivo")
    if args.flush is not None and args.flush <= 0:
        parser.error("--flush deve ser positivo")

    return args


def main(argv: list[str] | None = None) -> int:
    """Monta a fonte de dados e inicia o servidor TCP."""
    args = parse_args(argv)
    rng = random.Random(args.seed)

    if args.values_file is not None:
        replay = load_values(args.values_file)
        interval_ms = args.interval if args.interval is not None else replay.interval_ms
        flush_ms = args.flush if args.flush is not None else replay.flush_ms
        on_end = args.on_end if args.on_end is not None else replay.on_end

        def source_factory():
            return ValueSource(replay.values, on_end)

        print(
            f"replay de {len(replay.values)} valores de {args.values_file}"
            f" (on_end={on_end})"
        )
    else:
        interval_ms = args.interval if args.interval is not None else DEFAULT_INTERVAL_MS
        flush_ms = args.flush if args.flush is not None else DEFAULT_FLUSH_MS
        default_rate = {"enchente": 3.2, "seca": 0.65}.get(args.scenario, 0.0)
        rate = args.rate if args.rate is not None else default_rate

        def source_factory():
            return ScenarioSource(args.scenario, rate, interval_ms / 1000.0, rng)

        print(f"cenário {args.scenario} (rate={rate:g} cm/s)")

    return serve(interval_ms, flush_ms, source_factory, args)


if __name__ == "__main__":
    raise SystemExit(main())
