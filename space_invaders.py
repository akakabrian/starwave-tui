"""Entry point — `python space_invaders.py`."""
from __future__ import annotations

import argparse

from starwave_tui.app import run


def main() -> None:
    p = argparse.ArgumentParser(prog="starwave-tui")
    p.parse_args()
    run()


if __name__ == "__main__":
    main()
