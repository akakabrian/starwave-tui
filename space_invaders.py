"""Entry point — `python space_invaders.py`."""
from __future__ import annotations

import argparse

from space_invaders_tui.app import run


def main() -> None:
    p = argparse.ArgumentParser(prog="space-invaders-tui")
    p.parse_args()
    run()


if __name__ == "__main__":
    main()
