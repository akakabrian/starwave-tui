"""Space Invaders engine — pure Python, tick-driven.

Modeled on karateka-tui's ``Engine``: a fixed tick, a pub/sub event bus,
and all game logic in ``tick()``. See DECISIONS.md.

Coordinates are (x, y) with y growing downward. The play-area is
``FIELD_W`` columns wide by ``FIELD_H`` rows tall. Bullets are single
points; invaders occupy one cell each; the cannon is 3 cells wide drawn
as ``▄█▄`` (but collision tests a 3-cell hitbox centered on the cannon
x).
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any, Callable


# ---- field dimensions --------------------------------------------------

FIELD_W = 56          # play-area cell width
FIELD_H = 32          # play-area cell height
FLOOR_Y = 26          # invader-reaches-here → game over
CANNON_Y = 28         # cannon always lives on this row
SHIELD_Y = 24         # top row of shields
UFO_Y = 1             # mystery ship flies along this row

# ---- invader grid ------------------------------------------------------

INV_COLS = 11
INV_ROWS = 5
INV_DX = 4            # horizontal spacing (cells) between invader columns
INV_DY = 2            # vertical spacing between invader rows

# Row 0 is the TOP row in the grid (octopus). Row 4 is the BOTTOM
# (squid). This matches how the fleet is laid out visually on start.
ROW_TYPE = ("octopus", "octopus", "crab", "crab", "squid")
ROW_POINTS = {"squid": 30, "crab": 20, "octopus": 10}

# ---- UFO ----------------------------------------------------------------

UFO_INTERVAL_TICKS = 1500   # ≈ 25 s at 60 ms/tick
UFO_SPEED = 1               # cells per tick
UFO_POINTS = (50, 100, 150, 300)

# ---- bullets ------------------------------------------------------------

PLAYER_BULLET_SPEED = 2     # cells per tick (upward)
INVADER_BULLET_SPEED = 1    # cells per tick (downward)
INVADER_FIRE_PERIOD = 40    # base ticks between invader fires
# Speed of the fleet: march period is recomputed each step. See
# DECISIONS.md §4 for the formula.


# ---- dataclasses --------------------------------------------------------


@dataclass
class Invader:
    col: int
    row: int
    x: int
    y: int
    kind: str = "octopus"
    alive: bool = True

    def points(self) -> int:
        return ROW_POINTS[self.kind]


@dataclass
class Bullet:
    x: int
    y: int
    dy: int  # +1 for invader fire, -1 for player fire


@dataclass
class Ufo:
    x: int
    dx: int  # +1 or -1
    points: int
    alive: bool = True


@dataclass
class Shield:
    # origin (left-top) cell of the shield on the field
    x0: int
    y0: int
    w: int
    h: int
    # cells[row][col] True = brick, False = eroded / gap
    cells: list[list[bool]] = field(default_factory=list)

    def intact_count(self) -> int:
        return sum(1 for row in self.cells for c in row if c)

    def cell_at_field(self, x: int, y: int) -> tuple[int, int] | None:
        """Translate field (x, y) → (row, col) inside the shield grid.
        Returns None if (x, y) is outside this shield's bounding box."""
        lx, ly = x - self.x0, y - self.y0
        if 0 <= lx < self.w and 0 <= ly < self.h:
            return (ly, lx)
        return None


# Default 6x3 shield template — True = brick, False = gap.
SHIELD_TEMPLATE = [
    [False, True,  True,  True,  True,  False],
    [True,  True,  True,  True,  True,  True],
    [True,  True,  False, False, True,  True],
]


def make_shield(x0: int, y0: int) -> Shield:
    w, h = 6, 3
    cells = [list(row) for row in SHIELD_TEMPLATE]
    return Shield(x0=x0, y0=y0, w=w, h=h, cells=cells)


# ---- notification channel ----------------------------------------------


@dataclass
class Notification:
    kind: str
    text: str


# ---- engine ------------------------------------------------------------


class Engine:
    """Space Invaders game state + tick loop.

    Events:
      * 'tick' ()
      * 'fleet_step' ()
      * 'invader_killed' (Invader)
      * 'player_hit' ()
      * 'ufo_killed' (Ufo)
      * 'wave_clear' ()
      * 'game_over' (reason)
      * 'bonus_life' ()
      * 'notify' (Notification)
      * 'fire_player' ()
      * 'fire_invader' (bullet)
      * 'explosion' (x, y)
    """

    def __init__(self, seed: int | None = None) -> None:
        self.rng = random.Random(seed)
        self.tick_count = 0

        # Score / lives / wave
        self.score = 0
        self.high_score = 0
        self.lives = 3
        self.wave = 1
        self.bonus_at = 1000
        self.bonus_awarded = False

        # Terminal flags
        self.game_over = False
        self.game_over_reason: str | None = None
        self.paused = False

        # Fleet
        self.invaders: list[Invader] = []
        self.fleet_dir = 1          # +1 right, -1 left
        self.march_timer = 50
        self.descend_next = False

        # Player
        self.cannon_x = FIELD_W // 2
        self.player_bullet: Bullet | None = None
        self.respawn_ticks = 0      # lock-out after death

        # Invader fire
        self.invader_bullets: list[Bullet] = []
        self.invader_fire_timer = INVADER_FIRE_PERIOD

        # UFO
        self.ufo: Ufo | None = None
        self.ufo_timer = UFO_INTERVAL_TICKS

        # Shields
        self.shields: list[Shield] = []

        # Explosions: list of (x, y, ticks_remaining, kind)
        self.explosions: list[tuple[int, int, int, str]] = []

        # Pub/sub
        self._subs: dict[str, list[Callable[..., None]]] = {}
        self.log: list[Notification] = []

        # Initialise the first wave.
        self._spawn_wave(wave=1)
        self._spawn_shields()

    # --- pub/sub --------------------------------------------------------

    def on(self, event: str, cb: Callable[..., None]) -> None:
        self._subs.setdefault(event, []).append(cb)

    def emit(self, event: str, *args: Any, **kwargs: Any) -> None:
        for cb in list(self._subs.get(event, ())):
            cb(*args, **kwargs)

    def notify(self, kind: str, text: str) -> None:
        n = Notification(kind, text)
        self.log.append(n)
        if len(self.log) > 200:
            del self.log[:50]
        self.emit("notify", n)

    # --- spawn ----------------------------------------------------------

    def _spawn_wave(self, wave: int) -> None:
        """Lay out the 11x5 fleet. Each subsequent wave starts one row
        lower, clamped so the bottom row doesn't start below y=14."""
        self.invaders = []
        # Horizontal origin — centred fleet. Each column is INV_DX wide.
        fleet_pixel_w = (INV_COLS - 1) * INV_DX
        x0 = (FIELD_W - fleet_pixel_w) // 2
        # Vertical origin — wave 1 starts row-top at y=4.
        base_y = 4 + min(wave - 1, 5) * 1
        self.fleet_dir = 1
        self.descend_next = False
        self.march_timer = self._march_period()
        for r in range(INV_ROWS):
            for c in range(INV_COLS):
                self.invaders.append(Invader(
                    col=c,
                    row=r,
                    x=x0 + c * INV_DX,
                    y=base_y + r * INV_DY,
                    kind=ROW_TYPE[r],
                    alive=True,
                ))

    def _spawn_shields(self) -> None:
        """Place 4 shield bunkers evenly spaced along SHIELD_Y."""
        self.shields = []
        # 4 shields, each 6 wide; space evenly with 2-cell side margins.
        gap = (FIELD_W - 4 * 6) // 5
        x = gap
        for _ in range(4):
            self.shields.append(make_shield(x, SHIELD_Y))
            x += 6 + gap

    # --- march cadence --------------------------------------------------

    def _alive_count(self) -> int:
        return sum(1 for inv in self.invaders if inv.alive)

    def _march_period(self) -> int:
        """Ticks between fleet-step events. 55 → ~52, 1 → 3.
        See DECISIONS.md §4."""
        alive = self._alive_count() or 1
        # Difficulty bump: each wave shaves 2 off the max period.
        base = max(3, int(3 + alive * 0.9))
        base = max(3, base - (self.wave - 1) * 2)
        return base

    # --- input (player) -------------------------------------------------

    def move_cannon(self, dx: int) -> None:
        """Move the cannon by dx cells, clamped inside the playfield."""
        if self.game_over or self.paused or self.respawn_ticks > 0:
            return
        new_x = self.cannon_x + dx
        # Cannon is 3 cells wide → center must be in [1, FIELD_W-2].
        self.cannon_x = max(1, min(FIELD_W - 2, new_x))

    def fire(self) -> bool:
        """Player fires. Returns True if a bullet spawned (classic
        arcade: only one on screen; a second fire is a no-op)."""
        if self.game_over or self.paused or self.respawn_ticks > 0:
            return False
        if self.player_bullet is not None:
            return False
        self.player_bullet = Bullet(x=self.cannon_x, y=CANNON_Y - 1, dy=-1)
        self.emit("fire_player")
        return True

    def toggle_pause(self) -> bool:
        if self.game_over:
            return False
        self.paused = not self.paused
        return self.paused

    # --- tick -----------------------------------------------------------

    def tick(self) -> None:
        """Advance one simulation step. Safe to call when paused / over
        (no-op)."""
        if self.game_over or self.paused:
            return
        self.tick_count += 1

        # Respawn lockout — count down, then put the cannon back at
        # left-edge.
        if self.respawn_ticks > 0:
            self.respawn_ticks -= 1
            if self.respawn_ticks == 0:
                self.cannon_x = 4
            # Bullets still animate during respawn — visual polish.

        # Step bullets, check collisions, step fleet, step UFO, fire.
        self._step_player_bullet()
        self._step_invader_bullets()
        self._step_fleet()
        self._step_ufo()
        self._maybe_fire_invader()
        self._step_explosions()
        self._check_game_over()

        self.emit("tick")

    # --- fleet movement -------------------------------------------------

    def _step_fleet(self) -> None:
        if self.march_timer > 0:
            self.march_timer -= 1
            return
        # Time for a fleet step.
        self.march_timer = self._march_period()
        alive = [inv for inv in self.invaders if inv.alive]
        if not alive:
            return
        if self.descend_next:
            # Descend one row and flip direction.
            for inv in alive:
                inv.y += 1
            self.fleet_dir = -self.fleet_dir
            self.descend_next = False
        else:
            # March horizontally by 1 cell in current direction.
            for inv in alive:
                inv.x += self.fleet_dir
            # Did we touch an edge?
            min_x = min(inv.x for inv in alive)
            max_x = max(inv.x for inv in alive)
            if (self.fleet_dir > 0 and max_x >= FIELD_W - 2) or \
               (self.fleet_dir < 0 and min_x <= 1):
                self.descend_next = True
        self.emit("fleet_step")

    # --- bullets --------------------------------------------------------

    def _step_player_bullet(self) -> None:
        b = self.player_bullet
        if b is None:
            return
        for _ in range(PLAYER_BULLET_SPEED):
            b.y -= 1
            if b.y < 0:
                self.player_bullet = None
                return
            # Check shield hit.
            if self._hit_shield(b.x, b.y):
                self.player_bullet = None
                return
            # Check invader bullet collision (bullet-bullet).
            for ib in list(self.invader_bullets):
                if ib.x == b.x and ib.y == b.y:
                    self.invader_bullets.remove(ib)
                    self.player_bullet = None
                    return
            # Check UFO hit.
            if self.ufo is not None and self.ufo.alive and b.y == UFO_Y:
                if self.ufo.x == b.x or self.ufo.x == b.x - 1 or self.ufo.x == b.x + 1:
                    self._kill_ufo()
                    self.player_bullet = None
                    return
            # Check invader hit.
            hit = self._find_invader_at(b.x, b.y)
            if hit is not None:
                self._kill_invader(hit)
                self.player_bullet = None
                return

    def _step_invader_bullets(self) -> None:
        remaining: list[Bullet] = []
        for b in self.invader_bullets:
            killed = False
            for _ in range(INVADER_BULLET_SPEED):
                b.y += 1
                if b.y >= FIELD_H:
                    killed = True
                    break
                if self._hit_shield(b.x, b.y):
                    killed = True
                    break
                if b.y == CANNON_Y and self.respawn_ticks == 0:
                    # Hitbox: cannon is 3 cells wide.
                    if abs(b.x - self.cannon_x) <= 1:
                        self._kill_player()
                        killed = True
                        break
            if not killed:
                remaining.append(b)
        self.invader_bullets = remaining

    def _hit_shield(self, x: int, y: int) -> bool:
        for sh in self.shields:
            rc = sh.cell_at_field(x, y)
            if rc is None:
                continue
            r, c = rc
            if sh.cells[r][c]:
                sh.cells[r][c] = False
                return True
        return False

    def _find_invader_at(self, x: int, y: int) -> Invader | None:
        for inv in self.invaders:
            if inv.alive and inv.x == x and inv.y == y:
                return inv
        return None

    # --- invader fire ---------------------------------------------------

    def _maybe_fire_invader(self) -> None:
        self.invader_fire_timer -= 1
        if self.invader_fire_timer > 0:
            return
        # Wave-scaled fire cadence: higher waves fire more often.
        period = max(10, INVADER_FIRE_PERIOD - (self.wave - 1) * 4)
        # Next fire in a randomised window to avoid metronome.
        self.invader_fire_timer = period + self.rng.randint(-6, 10)
        # Pick a random column that has a live invader; the BOTTOMMOST
        # invader in that column is the one who fires.
        alive_cols: dict[int, Invader] = {}
        for inv in self.invaders:
            if not inv.alive:
                continue
            cur = alive_cols.get(inv.col)
            if cur is None or inv.y > cur.y:
                alive_cols[inv.col] = inv
        if not alive_cols:
            return
        shooter = self.rng.choice(list(alive_cols.values()))
        b = Bullet(x=shooter.x, y=shooter.y + 1, dy=+1)
        self.invader_bullets.append(b)
        self.emit("fire_invader", b)

    # --- UFO ------------------------------------------------------------

    def _step_ufo(self) -> None:
        if self.ufo is not None and self.ufo.alive:
            self.ufo.x += self.ufo.dx * UFO_SPEED
            if self.ufo.x < -2 or self.ufo.x > FIELD_W + 2:
                self.ufo = None
            return
        # Spawn timer.
        self.ufo_timer -= 1
        if self.ufo_timer <= 0:
            self.ufo_timer = UFO_INTERVAL_TICKS + self.rng.randint(-200, 300)
            # Alternate directions so it feels less random.
            last_dir = getattr(self, "_last_ufo_dir", -1)
            dx = -last_dir
            self._last_ufo_dir = dx
            start_x = -1 if dx > 0 else FIELD_W
            points = self.rng.choice(UFO_POINTS)
            self.ufo = Ufo(x=start_x, dx=dx, points=points, alive=True)
            self.notify("ufo", "mystery ship sighted")

    def _kill_ufo(self) -> None:
        if self.ufo is None:
            return
        self.ufo.alive = False
        pts = self.ufo.points
        self.add_score(pts)
        self.explosions.append((self.ufo.x, UFO_Y, 6, "ufo"))
        self.emit("ufo_killed", self.ufo)
        self.notify("ufo_hit", f"UFO! +{pts}")
        self.ufo = None

    # --- invader kill + wave clear -------------------------------------

    def _kill_invader(self, inv: Invader) -> None:
        inv.alive = False
        self.add_score(inv.points())
        self.explosions.append((inv.x, inv.y, 4, "invader"))
        self.emit("invader_killed", inv)
        # March period shortens as count drops → auto-updated on next step.
        if self._alive_count() == 0:
            self._start_next_wave()

    def _start_next_wave(self) -> None:
        self.wave += 1
        # Clear any lingering invader bullets (fair).
        self.invader_bullets.clear()
        self.ufo = None
        self._spawn_wave(wave=self.wave)
        # Shields do NOT regenerate — makes later waves harder.
        self.notify("wave", f"Wave {self.wave}")
        self.emit("wave_clear")

    # --- player kill + respawn -----------------------------------------

    def _kill_player(self) -> None:
        self.lives -= 1
        self.explosions.append((self.cannon_x, CANNON_Y, 6, "cannon"))
        # Any in-flight player bullet is lost.
        self.player_bullet = None
        self.emit("player_hit")
        self.notify("player_hit", f"Cannon destroyed ({self.lives} lives left)")
        if self.lives <= 0:
            self._trigger_game_over("No lives remaining.")
        else:
            self.respawn_ticks = 20   # ~1.2 s at 60 ms ticks

    # --- explosions -----------------------------------------------------

    def _step_explosions(self) -> None:
        remaining = []
        for x, y, t, k in self.explosions:
            t -= 1
            if t > 0:
                remaining.append((x, y, t, k))
        self.explosions = remaining

    # --- score / bonus --------------------------------------------------

    def add_score(self, pts: int) -> None:
        self.score += pts
        if self.score > self.high_score:
            self.high_score = self.score
        if (not self.bonus_awarded
                and self.score >= self.bonus_at
                and self.lives < 6):
            self.lives += 1
            self.bonus_awarded = True
            self.emit("bonus_life")
            self.notify("bonus", "Bonus life!")

    # --- game over ------------------------------------------------------

    def _check_game_over(self) -> None:
        if self.game_over:
            return
        # Any invader reached the floor?
        for inv in self.invaders:
            if inv.alive and inv.y >= FLOOR_Y:
                self._trigger_game_over("The invaders reached the Earth.")
                return

    def _trigger_game_over(self, reason: str) -> None:
        self.game_over = True
        self.game_over_reason = reason
        self.notify("game_over", reason)
        self.emit("game_over", reason)

    def restart(self) -> None:
        """Reset for a new game. Keeps high_score across runs."""
        high = self.high_score
        self.__init__(seed=None)
        self.high_score = high

    # --- state snapshot ------------------------------------------------

    def snapshot(self) -> dict[str, Any]:
        return {
            "tick": self.tick_count,
            "score": self.score,
            "high_score": self.high_score,
            "lives": self.lives,
            "wave": self.wave,
            "cannon_x": self.cannon_x,
            "game_over": self.game_over,
            "paused": self.paused,
            "alive_invaders": self._alive_count(),
            "shield_cells_intact": sum(s.intact_count() for s in self.shields),
            "march_period": self._march_period(),
            "player_bullet": (self.player_bullet.x, self.player_bullet.y)
                             if self.player_bullet else None,
            "invader_bullets": [(b.x, b.y) for b in self.invader_bullets],
            "ufo": None if self.ufo is None else {
                "x": self.ufo.x, "dx": self.ufo.dx,
                "points": self.ufo.points, "alive": self.ufo.alive,
            },
        }
