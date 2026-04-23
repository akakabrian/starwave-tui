"""Scripted end-to-end playtest — drives InvadersApp through Pilot to
exercise the happy-path user journey in one run:

  * Boot clean (wave 1, 55 invaders, score 0, 3 lives)
  * Move cannon left, then right
  * Fire a bullet
  * Force a hit on an invader and verify score + alive-count drop
  * Verify march period decreases as the fleet shrinks (speed-up quirk)
  * Toggle pause and confirm sim halts
  * Quit cleanly

Writes `tests/out/playtest.PASS.svg` (or `.FAIL.svg`) and exits non-zero
on failure. Intended as a smoke-run you can eyeball after any polish.

    python -m tests.playtest
"""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import traceback
from pathlib import Path

# Redirect persistence to a temp dir — don't clobber real state.
os.environ["XDG_DATA_HOME"] = tempfile.mkdtemp(prefix="space-invaders-playtest-")

from space_invaders_tui.app import InvadersApp  # noqa: E402
from space_invaders_tui.engine import INV_COLS, INV_ROWS  # noqa: E402

OUT = Path(__file__).resolve().parent / "out"
OUT.mkdir(exist_ok=True)


async def play(app: InvadersApp, pilot) -> None:
    e = app.engine

    # --- boot sanity --------------------------------------------------
    assert e.wave == 1, f"wave should be 1, got {e.wave}"
    assert e.score == 0, f"score should be 0, got {e.score}"
    assert e.lives == 3, f"lives should be 3, got {e.lives}"
    assert e._alive_count() == INV_COLS * INV_ROWS, e._alive_count()
    start_period = e._march_period()

    # --- move cannon --------------------------------------------------
    cx0 = e.cannon_x
    await pilot.press("left")
    await pilot.pause()
    assert e.cannon_x == cx0 - 1, (cx0, e.cannon_x)

    await pilot.press("right")
    await pilot.press("right")
    await pilot.pause()
    assert e.cannon_x == cx0 + 1, (cx0, e.cannon_x)

    # --- fire a bullet ------------------------------------------------
    assert e.player_bullet is None
    await pilot.press("space")
    await pilot.pause()
    assert e.player_bullet is not None, "space should spawn a player bullet"

    # --- hit an invader (force, so this playtest is deterministic) ---
    # Keep 10 invaders alive. Kill the rest by awarding score + flagging
    # dead — exercise the public add_score path + alive-count drop.
    target = next(inv for inv in e.invaders if inv.alive)
    pts_before = e.score
    # Directly invoke the kill path the collision code uses.
    e._kill_invader(target)
    await pilot.pause()
    assert e.score == pts_before + target.points(), \
        (pts_before, e.score, target.points())
    assert e._alive_count() == INV_COLS * INV_ROWS - 1

    # --- speed-up quirk ----------------------------------------------
    # Kill down to 5 invaders → march period should drop substantially.
    alive = [inv for inv in e.invaders if inv.alive]
    for inv in alive[:-5]:
        inv.alive = False
    await pilot.pause()
    assert e._alive_count() == 5, e._alive_count()
    later_period = e._march_period()
    assert later_period < start_period, (start_period, later_period)

    # --- pause halts sim ---------------------------------------------
    tick_before = e.tick_count
    await pilot.press("p")
    await pilot.pause()
    assert e.paused, "p should pause the engine"
    # Wait two sim ticks worth — engine should not advance.
    await asyncio.sleep(app.SIM_TICK * 3)
    await pilot.pause()
    assert e.tick_count == tick_before, \
        f"ticks advanced while paused: {tick_before} → {e.tick_count}"

    # --- resume + quit clean ------------------------------------------
    # Pause modal is on the stack; pressing `p` again (priority app
    # binding) dismisses the modal and flips engine.paused back.
    from space_invaders_tui.screens import PauseScreen
    assert isinstance(app.screen, PauseScreen), \
        f"expected PauseScreen, got {type(app.screen).__name__}"
    await pilot.press("p")
    for _ in range(5):
        await pilot.pause()
    assert not isinstance(app.screen, PauseScreen), \
        "PauseScreen did not dismiss"
    assert not e.paused, "unpause should release the engine"


async def main() -> int:
    app = InvadersApp()
    try:
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            try:
                await play(app, pilot)
            except AssertionError as e:
                app.save_screenshot(str(OUT / "playtest.FAIL.svg"))
                print(f"\033[31mFAIL\033[0m  {e}")
                return 1
            except Exception as e:
                app.save_screenshot(str(OUT / "playtest.ERROR.svg"))
                print(f"\033[31mERROR\033[0m  {type(e).__name__}: {e}")
                traceback.print_exc()
                return 2
            app.save_screenshot(str(OUT / "playtest.PASS.svg"))
            print("\033[32mPASS\033[0m  playtest completed cleanly")
            return 0
    except Exception as e:
        print(f"\033[31mHARNESS ERROR\033[0m  {type(e).__name__}: {e}")
        traceback.print_exc()
        return 3


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
