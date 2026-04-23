"""RL exposure hooks for space-invaders-tui.

State vector (compact, float32):
    [0..5]    cannon_x/W, bullet_present, bullet_x/W, bullet_y/H,
              respawn_norm, lives/3
    [6..9]    wave/10, score/5000, alive_invaders/55,
              shield_cells/54
    [10..11]  ufo_present, ufo_x/W
    [12..15]  fleet min_x/W, max_x/W, min_y/H, max_y/H,
    [16..17]  fleet_dir (-1/+1 -> 0..1), march_period_norm
    [18..33]  up-to-8 nearest invader bullets (rel_x/W, rel_y/H) to cannon
    [34..43]  bottommost-row occupancy per column (10 columns binned)

Total: 44 floats. <500.

Reward:
    + (score_delta) / 30.0
    - 2.0 on life lost
    - 5.0 terminal (game over)
    - 0.001 per tick
"""
from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:  # pragma: no cover
    from .engine import Engine

from .engine import FIELD_W, FIELD_H, INV_COLS, INV_ROWS


STATE_LEN = 44


def state_vector(engine: "Engine") -> np.ndarray:
    v = np.zeros(STATE_LEN, dtype=np.float32)
    v[0] = engine.cannon_x / FIELD_W
    if engine.player_bullet is not None:
        v[1] = 1.0
        v[2] = engine.player_bullet.x / FIELD_W
        v[3] = engine.player_bullet.y / FIELD_H
    v[4] = engine.respawn_ticks / 20.0
    v[5] = engine.lives / 3.0
    v[6] = engine.wave / 10.0
    v[7] = engine.score / 5000.0
    alive = [inv for inv in engine.invaders if inv.alive]
    v[8] = len(alive) / (INV_COLS * INV_ROWS)
    v[9] = sum(s.intact_count() for s in engine.shields) / 54.0
    if engine.ufo is not None and engine.ufo.alive:
        v[10] = 1.0
        v[11] = engine.ufo.x / FIELD_W

    if alive:
        xs = [inv.x for inv in alive]
        ys = [inv.y for inv in alive]
        v[12] = min(xs) / FIELD_W
        v[13] = max(xs) / FIELD_W
        v[14] = min(ys) / FIELD_H
        v[15] = max(ys) / FIELD_H
    v[16] = 0.0 if engine.fleet_dir < 0 else 1.0
    v[17] = min(1.0, engine.march_timer / 60.0)

    # Nearest invader bullets by y distance to cannon row.
    cannon_x = engine.cannon_x
    ibs = sorted(engine.invader_bullets, key=lambda b: -b.y)
    for i, b in enumerate(ibs[:8]):
        base = 18 + i * 2
        v[base + 0] = (b.x - cannon_x) / FIELD_W
        v[base + 1] = b.y / FIELD_H

    # Bottom-invader x-bin occupancy (10 bins).
    bin_w = max(1, FIELD_W // 10)
    for inv in alive:
        b = min(9, inv.x // bin_w)
        # Track max y per column-bin.
        v[34 + b] = max(v[34 + b], inv.y / FIELD_H)
    return v


def state_vector_len() -> int:
    return STATE_LEN


def compute_reward(prev_score: int, prev_lives: int, prev_game_over: bool,
                   engine: "Engine") -> float:
    score_delta = engine.score - prev_score
    r = score_delta / 30.0
    lives_delta = engine.lives - prev_lives
    if lives_delta < 0:
        r += -2.0 * abs(lives_delta)
    if engine.game_over and not prev_game_over:
        r += -5.0
    r += -0.001
    return float(r)


def is_terminal(engine: "Engine") -> bool:
    return bool(engine.game_over)
