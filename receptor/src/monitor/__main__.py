"""Ponto de entrada: python -m src.monitor."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from . import config
from .infra.repository import Repository
from .services.collector import Collector
from .ui.main_window import MainWindow


def _parse_args(argv: list[str]) -> tuple[list[str], Path]:
    """Extrai ``--db`` de ``argv``; devolve args do Qt e caminho do banco."""
    db_path = config.default_db_path()
    rest = [argv[0]] if argv else ["-m"]
    index = 1

    while index < len(argv):
        arg = argv[index]
        if arg == "--db" and index + 1 < len(argv):
            db_path = Path(argv[index + 1]).expanduser()
            index += 2
            continue
        if arg.startswith("--db="):
            db_path = Path(arg.split("=", 1)[1]).expanduser()
            index += 1
            continue
        rest.append(arg)
        index += 1

    return rest, db_path


def main(argv: list[str] | None = None) -> int:
    """Cria a aplicação, abre o banco e executa o loop do Qt."""
    args = list(sys.argv if argv is None else argv)
    qt_argv, db_path = _parse_args(args)

    app = QApplication(qt_argv)
    app.setApplicationName(config.APP_NAME)

    repository = Repository(db_path)
    collector = Collector(repository)
    window = MainWindow(collector)
    window.show()

    try:
        return app.exec()
    finally:
        collector.shutdown()
        repository.close()


if __name__ == "__main__":
    raise SystemExit(main())
