from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler

from app import paths


def setup_logging(debug: bool = False) -> None:
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if debug else logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    fh = RotatingFileHandler(paths.logs_dir() / "turbex.log", maxBytes=2_000_000, backupCount=3,
                             encoding="utf-8")
    fh.setFormatter(fmt)
    root.addHandler(fh)
    if sys.stderr is not None:  # pythonw / frozen GUI builds have no stderr
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        root.addHandler(sh)

    def hook(exc_type, exc, tb):
        logging.getLogger("turbex").critical("Unhandled exception", exc_info=(exc_type, exc, tb))
    sys.excepthook = hook
