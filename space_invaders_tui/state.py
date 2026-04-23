"""Persistence — high score + sound toggle.

Stored in `$XDG_DATA_HOME/space-invaders-tui/state.json`.
Schema:

    {
      "high_score": 23450,
      "sound_enabled": false
    }
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


def _data_dir() -> Path:
    base = os.environ.get("XDG_DATA_HOME")
    if base:
        return Path(base) / "space-invaders-tui"
    return Path.home() / ".local" / "share" / "space-invaders-tui"


STATE_PATH = _data_dir() / "state.json"


def load() -> dict[str, Any]:
    """Read the state blob. Empty defaults if missing / corrupt — never
    crash the game over a bad save file."""
    if not STATE_PATH.exists():
        return {"high_score": 0, "sound_enabled": False}
    try:
        with open(STATE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        try:
            STATE_PATH.rename(STATE_PATH.with_suffix(".corrupt.json"))
        except OSError:
            pass
        return {"high_score": 0, "sound_enabled": False}
    data.setdefault("high_score", 0)
    data.setdefault("sound_enabled", False)
    return data


def save(data: dict[str, Any]) -> None:
    """Atomic write — .tmp then rename."""
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_PATH.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    tmp.replace(STATE_PATH)


def record_high_score(data: dict[str, Any], score: int) -> bool:
    """Update high score if beaten. Returns True if new record."""
    cur = int(data.get("high_score", 0))
    if score > cur:
        data["high_score"] = score
        return True
    return False
