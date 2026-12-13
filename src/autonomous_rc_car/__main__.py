"""Module entry point for `python -m autonomous_rc_car`."""

from __future__ import annotations

import sys

from autonomous_rc_car.cli import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
