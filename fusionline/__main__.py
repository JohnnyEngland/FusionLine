"""Punkt wejścia `python3 -m fusionline`."""
from __future__ import annotations

import sys

from .cli import main


def run() -> int:
    code = main(sys.argv[1:])
    if code is not None:
        return code
    from .app import main as gui_main

    return gui_main([])


if __name__ == "__main__":
    raise SystemExit(run())
