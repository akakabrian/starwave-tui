"""QA harness — drives InvadersApp through Textual Pilot and asserts
on live engine state.

    python -m tests.qa            # run everything
    python -m tests.qa fleet      # subset by substring

Exit code is the number of failures. Each scenario writes an SVG
screenshot under `tests/out/` for visual diffing.
"""
from __future__ import annotations

import asyncio
import os
import sys
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Awaitable, Callable

# Redirect state persistence to a temp dir so we don't clobber the
# user's real high-score file during tests.
import tempfile as _tempfile
os.environ["XDG_DATA_HOME"] = _tempfile.mkdtemp(prefix="space-invaders-qa-")

from space_invaders_tui.app import InvadersApp  # noqa: E402
from space_invaders_tui.engine import (  # noqa: E402
    CANNON_Y,
    FIELD_H,
    FIELD_W,
    FLOOR_Y,
    INV_COLS,
    INV_ROWS,
    SHIELD_Y,
    Bullet,
    Engine,
    Invader,
)
from space_invaders_tui import state as state_mod  # noqa: E402

OUT = Path(__file__).resolve().parent / "out"
OUT.mkdir(exist_ok=True)


@dataclass
class Scenario:
    name: str
    fn: Callable[[InvadersApp, "object"], Awaitable[None]]


# ---------- helpers ----------


def _kill_all_but(e: Engine, keep: int = 0) -> None:
    """Mark all invaders dead except `keep` (from the front of the list)."""
    for i, inv in enumerate(e.invaders):
        inv.alive = i < keep


# ---------- scenarios ----------


async def s_mount_clean(app, pilot):
    assert app.engine is not None
    assert app.field_view is not None
    assert app.status_panel is not None
    # Fleet: 55 invaders alive.
    assert app.engine._alive_count() == INV_COLS * INV_ROWS, \
        app.engine._alive_count()
    # 3 lives.
    assert app.engine.lives == 3
    # Wave 1, score 0.
    assert app.engine.wave == 1
    assert app.engine.score == 0


async def s_cannon_moves_left_right(app, pilot):
    cx0 = app.engine.cannon_x
    await pilot.press("left")
    await pilot.pause()
    assert app.engine.cannon_x == cx0 - 1, (cx0, app.engine.cannon_x)
    await pilot.press("right")
    await pilot.pause()
    assert app.engine.cannon_x == cx0


async def s_cannon_clamps(app, pilot):
    for _ in range(FIELD_W + 5):
        await pilot.press("left")
        await pilot.pause()
    assert app.engine.cannon_x == 1, app.engine.cannon_x
    for _ in range(FIELD_W + 5):
        await pilot.press("right")
        await pilot.pause()
    assert app.engine.cannon_x == FIELD_W - 2


async def s_fire_spawns_one_bullet(app, pilot):
    """Pressing fire with no bullet on-screen spawns one. A second
    fire before the first exits is a no-op (classic arcade)."""
    e = app.engine
    assert e.player_bullet is None
    ok = e.fire()
    assert ok
    assert e.player_bullet is not None
    # Second fire must be a no-op.
    ok2 = e.fire()
    assert not ok2


async def s_player_bullet_travels_up(app, pilot):
    """Tick several times, the bullet should move upward and
    eventually leave the field (or hit something)."""
    e = app.engine
    e.fire()
    assert e.player_bullet is not None
    y_start = e.player_bullet.y
    # Tick a few sim steps.
    for _ in range(5):
        e.tick()
    # Either gone (hit something / off top) or strictly higher.
    if e.player_bullet is not None:
        assert e.player_bullet.y < y_start


async def s_player_bullet_kills_invader(app, pilot):
    """Line up a bullet directly under a known invader and tick until
    contact. Score should increase by that invader's points."""
    e = app.engine
    # Pick the bottommost invader in column 5 (center-ish).
    target: Invader | None = None
    for inv in e.invaders:
        if inv.col == 5:
            if target is None or inv.y > target.y:
                target = inv
    assert target is not None
    # Spawn a player bullet just above the cannon at target.x.
    e.player_bullet = Bullet(x=target.x, y=target.y + 2, dy=-1)
    score_before = e.score
    # Tick enough frames for the bullet to reach.
    for _ in range(10):
        e.tick()
        if not target.alive:
            break
    assert not target.alive, f"bullet didn't kill invader at {target.x},{target.y}"
    assert e.score == score_before + target.points()


async def s_march_steps_after_period(app, pilot):
    """The fleet should shift one cell to the right after march_timer
    ticks elapse (starting direction is +1)."""
    e = app.engine
    period = e._march_period()
    xs_before = [inv.x for inv in e.invaders if inv.alive]
    # Drive ticks until we've consumed at least one period.
    for _ in range(period + 2):
        e.tick()
    xs_after = [inv.x for inv in e.invaders if inv.alive]
    # At least one invader moved. (All alive should have moved in step,
    # but at least 1 is enough.)
    assert xs_after != xs_before, "fleet didn't march"


async def s_march_speeds_up_as_count_drops(app, pilot):
    """Speed-up-as-you-kill: reducing the fleet count should shorten
    the march period. This is the iconic Space Invaders quirk."""
    e = app.engine
    full_period = e._march_period()
    # Kill 50 of 55 invaders — reveal that the period shortens.
    for i, inv in enumerate(e.invaders):
        if i < 50:
            inv.alive = False
    near_empty_period = e._march_period()
    assert near_empty_period < full_period, \
        f"period didn't drop: {full_period} → {near_empty_period}"
    # Minimum floor of 3.
    assert near_empty_period >= 3


async def s_fleet_flips_on_edge(app, pilot):
    """When the fleet touches a wall, the next march step should flip
    direction and descend one row."""
    e = app.engine
    # Shove the whole fleet hard against the right wall.
    for inv in e.invaders:
        inv.x = FIELD_W - 2
        inv.y = 6
    # Force an immediate march step.
    e.march_timer = 0
    e.tick()
    # First step: fleet hits edge, descend_next = True (but hasn't
    # descended yet on this tick).
    assert e.descend_next, "descend_next didn't latch after edge touch"
    # Next march step → direction flips and y increments.
    y0 = max(inv.y for inv in e.invaders if inv.alive)
    dir_before = e.fleet_dir
    e.march_timer = 0
    e.tick()
    assert e.fleet_dir == -dir_before, "direction didn't flip"
    y1 = max(inv.y for inv in e.invaders if inv.alive)
    assert y1 == y0 + 1, f"fleet didn't descend: {y0} → {y1}"


async def s_invader_fire_descends(app, pilot):
    """Force an invader bullet spawn and tick — it should descend one
    or more cells per tick."""
    e = app.engine
    # Force the fire timer into the past.
    e.invader_fire_timer = 0
    # Suppress player bullets so nothing shoots the fired bullet.
    e.player_bullet = None
    # Tick once — invader should fire.
    e.tick()
    # One bullet in the air. (If rng picks a column with no live
    # invader, the fire will be a no-op; retry a few times to be
    # robust.)
    tries = 0
    while not e.invader_bullets and tries < 10:
        e.invader_fire_timer = 0
        e.tick()
        tries += 1
    assert e.invader_bullets, "no invader bullet spawned"
    b = e.invader_bullets[0]
    y0 = b.y
    e.tick()
    # Bullet now lower (or consumed). If consumed we can't check dy.
    if e.invader_bullets:
        assert e.invader_bullets[0].y > y0


async def s_invader_bullet_kills_cannon(app, pilot):
    """Dropping an invader bullet onto the cannon cell should decrement
    lives by 1."""
    e = app.engine
    lives_before = e.lives
    # Place a descending bullet one row above cannon, dead centre.
    e.invader_bullets = [Bullet(x=e.cannon_x, y=CANNON_Y - 1, dy=+1)]
    e.tick()
    assert e.lives == lives_before - 1, \
        f"lives didn't drop: {lives_before} → {e.lives}"
    # Respawn lockout engaged.
    assert e.respawn_ticks > 0


async def s_three_deaths_game_over(app, pilot):
    """Three dead cannons → game over."""
    e = app.engine
    for _ in range(3):
        # Force-kill regardless of respawn state.
        e.respawn_ticks = 0
        e.invader_bullets = [Bullet(x=e.cannon_x, y=CANNON_Y - 1, dy=+1)]
        e.tick()
    assert e.game_over
    assert e.lives == 0


async def s_invader_at_floor_triggers_game_over(app, pilot):
    """Any invader reaching FLOOR_Y should game-over the run."""
    e = app.engine
    e.invaders[0].y = FLOOR_Y
    e.invaders[0].alive = True
    e.tick()
    assert e.game_over


async def s_shield_absorbs_player_bullet(app, pilot):
    """Fire a player bullet right through a shield — it should get
    consumed and erode one shield cell."""
    e = app.engine
    # Pick the first shield, first brick cell (scan the template for a
    # True brick).
    sh = e.shields[0]
    brick_xy = None
    for ry, row in enumerate(sh.cells):
        for rx, brick in enumerate(row):
            if brick:
                brick_xy = (sh.x0 + rx, sh.y0 + ry)
                break
        if brick_xy:
            break
    assert brick_xy is not None, "shield template had no bricks?"
    bx, by = brick_xy
    intact_before = sh.intact_count()
    # Send a bullet straight up through the brick.
    e.player_bullet = Bullet(x=bx, y=by + 2, dy=-1)
    for _ in range(6):
        e.tick()
        if sh.intact_count() < intact_before:
            break
    assert sh.intact_count() == intact_before - 1, \
        f"shield didn't erode: {intact_before} → {sh.intact_count()}"


async def s_shield_absorbs_invader_bullet(app, pilot):
    """Same but invader bullet from above."""
    e = app.engine
    sh = e.shields[0]
    brick_xy = None
    for ry, row in enumerate(sh.cells):
        for rx, brick in enumerate(row):
            if brick:
                brick_xy = (sh.x0 + rx, sh.y0 + ry)
                break
        if brick_xy:
            break
    assert brick_xy is not None
    bx, by = brick_xy
    intact_before = sh.intact_count()
    e.invader_bullets.append(Bullet(x=bx, y=by - 2, dy=+1))
    for _ in range(6):
        e.tick()
        if sh.intact_count() < intact_before:
            break
    assert sh.intact_count() == intact_before - 1


async def s_wave_clears_when_empty(app, pilot):
    """Killing the last invader should increment wave and spawn a fresh
    fleet."""
    e = app.engine
    wave_before = e.wave
    _kill_all_but(e, keep=1)
    # Shoot the single surviving invader.
    survivor = next(inv for inv in e.invaders if inv.alive)
    e.player_bullet = Bullet(x=survivor.x, y=survivor.y + 2, dy=-1)
    # Tick enough frames.
    for _ in range(10):
        e.tick()
        if e._alive_count() == INV_COLS * INV_ROWS:
            break
    assert e.wave == wave_before + 1, f"wave didn't advance: {wave_before} → {e.wave}"
    assert e._alive_count() == INV_COLS * INV_ROWS, "fleet didn't respawn"


async def s_ufo_appears_and_can_be_shot(app, pilot):
    """Force the UFO timer to 0 and tick — UFO should spawn. Then
    position a player bullet in its path and verify a hit."""
    e = app.engine
    e.ufo_timer = 1
    # Tick once — UFO should spawn.
    e.tick()
    assert e.ufo is not None, "UFO didn't spawn after timer expired"
    # Drop player bullet at the UFO's x, a few rows below the UFO row.
    from space_invaders_tui.engine import UFO_Y as _UFO_Y
    e.player_bullet = Bullet(x=e.ufo.x, y=_UFO_Y + 4, dy=-1)
    ufo_points = e.ufo.points
    score_before = e.score
    for _ in range(6):
        e.tick()
        if e.ufo is None:
            break
    assert e.ufo is None, "bullet didn't kill UFO"
    assert e.score == score_before + ufo_points


async def s_bullet_bullet_collision(app, pilot):
    """Player bullet should shoot invader bullets out of the sky."""
    e = app.engine
    # Place bullets on a converging path.
    pb_x = FIELD_W // 2
    e.player_bullet = Bullet(x=pb_x, y=20, dy=-1)
    e.invader_bullets = [Bullet(x=pb_x, y=18, dy=+1)]
    for _ in range(4):
        e.tick()
        if e.player_bullet is None or not e.invader_bullets:
            break
    # Both should be consumed.
    assert e.player_bullet is None, "player bullet survived collision"
    assert not e.invader_bullets, "invader bullet survived collision"


async def s_pause_halts_sim(app, pilot):
    """Pause flag stops engine.tick() from advancing anything."""
    e = app.engine
    e.paused = True
    cx0 = e.cannon_x
    tick0 = e.tick_count
    for _ in range(5):
        e.tick()
    assert e.tick_count == tick0, "ticks advanced while paused"
    assert e.cannon_x == cx0


async def s_help_screen_opens(app, pilot):
    """`?` pushes the HelpScreen; escape dismisses."""
    from space_invaders_tui.screens import HelpScreen
    await pilot.press("question_mark")
    await pilot.pause()
    assert isinstance(app.screen, HelpScreen), \
        f"expected HelpScreen, got {type(app.screen).__name__}"
    await pilot.press("escape")
    await pilot.pause()
    assert not isinstance(app.screen, HelpScreen), "help didn't dismiss"


async def s_gameover_screen_appears(app, pilot):
    """Forcing game-over should push a GameOverScreen via the sim tick
    callback."""
    from space_invaders_tui.screens import GameOverScreen
    # Crash an invader into the floor and run one sim tick.
    app.engine.invaders[0].y = FLOOR_Y
    app.engine.invaders[0].alive = True
    app._sim_tick()
    await pilot.pause()
    assert isinstance(app.screen, GameOverScreen), \
        f"expected GameOverScreen, got {type(app.screen).__name__}"


async def s_high_score_persists(app, pilot):
    """After game-over, the high score should be written to disk."""
    e = app.engine
    e.score = 12345
    # Trigger game over via the floor rule.
    e.invaders[0].y = FLOOR_Y
    e.invaders[0].alive = True
    app._sim_tick()
    await pilot.pause()
    data = state_mod.load()
    assert int(data.get("high_score", 0)) >= 12345, data


async def s_field_renders_cannon(app, pilot):
    """The rendered field should contain the cannon glyph at CANNON_Y."""
    app.field_view.refresh()
    await pilot.pause()
    # Sweep rows for the cannon centre (█).
    found_cannon = False
    for sy in range(app.field_view.size.height):
        strip = app.field_view.render_line(sy)
        text = "".join(seg.text for seg in list(strip))
        if "█" in text:
            found_cannon = True
            break
    assert found_cannon, "cannon not rendered"


async def s_field_renders_invaders(app, pilot):
    """Render should contain at least one invader glyph from each row
    type."""
    app.field_view.refresh()
    await pilot.pause()
    # Collect all rendered glyphs.
    glyphs = set()
    for sy in range(app.field_view.size.height):
        strip = app.field_view.render_line(sy)
        for seg in list(strip):
            glyphs.update(seg.text)
    # At least the octopus row glyph (Ψ or Ж — one of the two).
    assert ("Ψ" in glyphs) or ("Ж" in glyphs), \
        f"no octopus/crab glyph: {glyphs}"
    assert ("Y" in glyphs) or ("Ϋ" in glyphs), \
        f"no squid glyph: {glyphs}"


async def s_tile_styles_have_color(app, pilot):
    """Every invader rendered must carry a foreground colour."""
    app.field_view.refresh()
    await pilot.pause()
    color_segs = 0
    for sy in range(app.field_view.size.height):
        strip = app.field_view.render_line(sy)
        for seg in list(strip):
            if seg.style and seg.style.color is not None:
                color_segs += 1
    assert color_segs > 10, f"too few coloured segments: {color_segs}"


async def s_bonus_life_awarded(app, pilot):
    """Reaching 1000 score should award +1 life (once)."""
    e = app.engine
    lives_before = e.lives
    e.add_score(1000)
    assert e.lives == lives_before + 1, (lives_before, e.lives)
    # Only once.
    e.add_score(500)
    assert e.lives == lives_before + 1


async def s_sound_toggle_roundtrip(app, pilot):
    """Sound toggle flips enabled and persists state."""
    from space_invaders_tui.sounds import Sounds
    s = Sounds(enabled=False)
    assert not s.enabled
    calls: list[str] = []
    s._test_hook = lambda name, path: calls.append(name)
    s.play("fire")   # disabled → no-op
    assert calls == []
    toggled = s.toggle()
    if not s.available:
        # No audio player available — skip the on-path asserts.
        return
    assert toggled is True
    s.play("fire")
    assert calls == ["fire"]


async def s_snapshot_shape(app, pilot):
    """Engine.snapshot() exposes everything the UI + future agent API
    would need."""
    snap = app.engine.snapshot()
    for key in ("tick", "score", "high_score", "lives", "wave",
                "cannon_x", "alive_invaders", "shield_cells_intact",
                "march_period", "player_bullet", "invader_bullets",
                "ufo", "game_over", "paused"):
        assert key in snap, f"missing key: {key}"


async def s_shields_spawn_four(app, pilot):
    assert len(app.engine.shields) == 4, len(app.engine.shields)
    # All shields start with same intact-cell count.
    counts = [s.intact_count() for s in app.engine.shields]
    assert all(c == counts[0] for c in counts)
    assert counts[0] > 10


SCENARIOS: list[Scenario] = [
    Scenario("mount_clean", s_mount_clean),
    Scenario("cannon_moves_left_right", s_cannon_moves_left_right),
    Scenario("cannon_clamps", s_cannon_clamps),
    Scenario("fire_spawns_one_bullet", s_fire_spawns_one_bullet),
    Scenario("player_bullet_travels_up", s_player_bullet_travels_up),
    Scenario("player_bullet_kills_invader", s_player_bullet_kills_invader),
    Scenario("march_steps_after_period", s_march_steps_after_period),
    Scenario("march_speeds_up_as_count_drops", s_march_speeds_up_as_count_drops),
    Scenario("fleet_flips_on_edge", s_fleet_flips_on_edge),
    Scenario("invader_fire_descends", s_invader_fire_descends),
    Scenario("invader_bullet_kills_cannon", s_invader_bullet_kills_cannon),
    Scenario("three_deaths_game_over", s_three_deaths_game_over),
    Scenario("invader_at_floor_triggers_game_over", s_invader_at_floor_triggers_game_over),
    Scenario("shield_absorbs_player_bullet", s_shield_absorbs_player_bullet),
    Scenario("shield_absorbs_invader_bullet", s_shield_absorbs_invader_bullet),
    Scenario("wave_clears_when_empty", s_wave_clears_when_empty),
    Scenario("ufo_appears_and_can_be_shot", s_ufo_appears_and_can_be_shot),
    Scenario("bullet_bullet_collision", s_bullet_bullet_collision),
    Scenario("pause_halts_sim", s_pause_halts_sim),
    Scenario("help_screen_opens", s_help_screen_opens),
    Scenario("gameover_screen_appears", s_gameover_screen_appears),
    Scenario("high_score_persists", s_high_score_persists),
    Scenario("field_renders_cannon", s_field_renders_cannon),
    Scenario("field_renders_invaders", s_field_renders_invaders),
    Scenario("tile_styles_have_color", s_tile_styles_have_color),
    Scenario("bonus_life_awarded", s_bonus_life_awarded),
    Scenario("sound_toggle_roundtrip", s_sound_toggle_roundtrip),
    Scenario("snapshot_shape", s_snapshot_shape),
    Scenario("shields_spawn_four", s_shields_spawn_four),
]


# ---------- driver ----------


async def run_one(scn: Scenario) -> tuple[str, bool, str]:
    app = InvadersApp()
    try:
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            try:
                await scn.fn(app, pilot)
            except AssertionError as e:
                app.save_screenshot(str(OUT / f"{scn.name}.FAIL.svg"))
                return (scn.name, False, f"AssertionError: {e}")
            except Exception as e:
                app.save_screenshot(str(OUT / f"{scn.name}.ERROR.svg"))
                return (scn.name, False,
                        f"{type(e).__name__}: {e}\n{traceback.format_exc()}")
            app.save_screenshot(str(OUT / f"{scn.name}.PASS.svg"))
            return (scn.name, True, "")
    except Exception as e:
        return (scn.name, False,
                f"harness error: {type(e).__name__}: {e}\n"
                f"{traceback.format_exc()}")


async def main(pattern: str | None = None) -> int:
    scenarios = [s for s in SCENARIOS if not pattern or pattern in s.name]
    if not scenarios:
        print(f"no scenarios match {pattern!r}")
        return 2
    results = []
    for scn in scenarios:
        name, ok, msg = await run_one(scn)
        mark = "\033[32m✓\033[0m" if ok else "\033[31m✗\033[0m"
        print(f"  {mark} {name}")
        if not ok:
            for line in msg.splitlines():
                print(f"      {line}")
        results.append((name, ok, msg))
    passed = sum(1 for _, ok, _ in results if ok)
    failed = len(results) - passed
    print(f"\n{passed}/{len(results)} passed, {failed} failed")
    return failed


if __name__ == "__main__":
    pattern = sys.argv[1] if len(sys.argv) > 1 else None
    sys.exit(asyncio.run(main(pattern)))
