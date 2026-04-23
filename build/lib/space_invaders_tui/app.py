"""Textual app for space-invaders-tui.

Layout: FieldView takes most of the screen; a right-rail StatusPanel
shows score / high score / lives / wave / alive-invader count; flash
bar below the field shows transient messages.

Keys documented in DECISIONS.md §13.
"""
from __future__ import annotations

from rich.segment import Segment
from rich.style import Style
from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.strip import Strip
from textual.widget import Widget
from textual.widgets import Footer, Header, Static

from . import sprites
from . import state as state_mod
from .engine import (
    CANNON_Y,
    FIELD_H,
    FIELD_W,
    UFO_Y,
    Engine,
)
from .screens import GameOverScreen, HelpScreen, PauseScreen
from .sounds import Sounds


# ---- field render -------------------------------------------------------


class FieldView(Widget):
    """Renders the playfield each frame.

    Strategy: full-viewport redraw at 6 Hz animation + on-state-change.
    The field is 56×32, so a full redraw is ~1800 cells — cheap. We
    centre the field inside the widget and pad with the widget bg.
    """

    # Cache of the last-built field matrix, keyed by a tuple of
    # state-capturing ints/bools. `None` until the first paint. The
    # key tuple must match the construction in `render_line()`.
    _matrix_cache: (
        tuple[
            tuple[int, int, int, bool, int, bool, int, int],
            list[list[tuple[str, Style]]],
        ]
        | None
    )

    def __init__(self, engine: Engine) -> None:
        super().__init__()
        self.engine = engine
        # Animation frame counter — bumped by the app's 6 Hz pulse.
        self._frame = 0
        # Pre-built row of spaces for blank segments (perf micro-opt —
        # saves building a new `" " * N` string per row per repaint).
        self._blank_cache: dict[int, str] = {}
        self._matrix_cache = None

    # --- sizing ---------------------------------------------------------

    def field_pixel_size(self) -> tuple[int, int]:
        return FIELD_W, FIELD_H

    def _blank(self, n: int) -> str:
        s = self._blank_cache.get(n)
        if s is None:
            s = " " * n
            self._blank_cache[n] = s
        return s

    # --- helpers --------------------------------------------------------

    def _field_background(self, x: int, y: int) -> tuple[str, Style]:
        """Return (glyph, style) for the empty-cell background at field
        (x, y). Sparse starfield pattern per sprites.star_at()."""
        if sprites.star_at(x, y):
            return sprites.STAR_GLYPH, sprites.STAR_STYLE
        return sprites.FIELD_BG_BLANK, sprites.FIELD_BG

    def _build_field_matrix(self) -> list[list[tuple[str, Style]]]:
        """Build a FIELD_W × FIELD_H grid of (glyph, style) tuples by
        painting layers in z-order: background → stars → shields → UFO
        → invaders → bullets → cannon → explosions.

        This is rebuilt each `render_line` call (we'd be painting all
        rows anyway). Per-field cost ≈ 1.5 ms for 56×32 on CPython."""
        W, H = FIELD_W, FIELD_H
        grid: list[list[tuple[str, Style]]] = [
            [self._field_background(x, y) for x in range(W)]
            for y in range(H)
        ]
        e = self.engine
        frame = self._frame

        # Shields.
        for sh in e.shields:
            for ry, row in enumerate(sh.cells):
                for rx, brick in enumerate(row):
                    if not brick:
                        continue
                    fx, fy = sh.x0 + rx, sh.y0 + ry
                    if 0 <= fx < W and 0 <= fy < H:
                        grid[fy][fx] = (sprites.SHIELD_GLYPH, sprites.SHIELD_STYLE)

        # UFO.
        if e.ufo is not None and e.ufo.alive:
            ufo_frame = frame & 1
            if 0 <= e.ufo.x < W:
                grid[UFO_Y][e.ufo.x] = (
                    sprites.UFO_FRAMES[ufo_frame],
                    sprites.UFO_STYLE,
                )

        # Invaders.
        for inv in e.invaders:
            if not inv.alive:
                continue
            if 0 <= inv.x < W and 0 <= inv.y < H:
                glyph = sprites.sprite_for(inv.kind, frame)
                style = sprites.INV_STYLE.get(inv.kind, sprites.INV_STYLE["crab"])
                grid[inv.y][inv.x] = (glyph, style)

        # Invader bullets — glyph rotates each frame so they read as
        # wiggling.
        for b in e.invader_bullets:
            if 0 <= b.x < W and 0 <= b.y < H:
                glyph = sprites.INVADER_BULLET_FRAMES[frame % 4]
                grid[b.y][b.x] = (glyph, sprites.INVADER_BULLET_STYLE)

        # Player bullet.
        if e.player_bullet is not None:
            b = e.player_bullet
            if 0 <= b.x < W and 0 <= b.y < H:
                grid[b.y][b.x] = (
                    sprites.PLAYER_BULLET_GLYPH,
                    sprites.PLAYER_BULLET_STYLE,
                )

        # Cannon — only draw if not respawning.
        if e.respawn_ticks == 0 and not e.game_over:
            cx = e.cannon_x
            cy = CANNON_Y
            for dx, glyph in zip((-1, 0, 1), sprites.CANNON_SPRITE):
                fx = cx + dx
                if 0 <= fx < W and 0 <= cy < H:
                    grid[cy][fx] = (glyph, sprites.CANNON_STYLE)

        # Explosions — draw last, on top.
        for x, y, ttl, kind in e.explosions:
            if 0 <= x < W and 0 <= y < H:
                # Pick a frame based on ttl (older = later in sequence).
                fi = min(len(sprites.EXPLOSION_FRAMES) - 1, 6 - ttl)
                fi = max(0, fi)
                glyph = sprites.EXPLOSION_FRAMES[fi]
                grid[y][x] = (glyph, sprites.EXPLOSION_STYLE)

        return grid

    # --- render_line ----------------------------------------------------

    def render_line(self, y: int) -> Strip:
        width = self.size.width
        height = self.size.height
        field_w, field_h = self.field_pixel_size()
        off_x = max(0, (width - field_w) // 2)
        off_y = max(0, (height - field_h) // 2)

        # Outside the field → full-width field-bg blank.
        if y < off_y or y >= off_y + field_h:
            return Strip([Segment(self._blank(width), sprites.FIELD_BG)], width)

        # Cache the full matrix across render_line calls within one
        # paint — every row of one frame uses it. We key by the current
        # frame counter + a screen-size tuple so changes invalidate.
        cache = self._matrix_cache
        key = (self._frame, self.engine.tick_count, self.engine.cannon_x,
               bool(self.engine.player_bullet),
               len(self.engine.invader_bullets),
               bool(self.engine.ufo), field_w, field_h)
        if cache is None or cache[0] != key:
            matrix = self._build_field_matrix()
            self._matrix_cache = (key, matrix)
        else:
            matrix = cache[1]

        local_y = y - off_y
        row = matrix[local_y]

        segs: list[Segment] = []
        if off_x > 0:
            segs.append(Segment(self._blank(off_x), sprites.FIELD_BG))
        # Run-length encode consecutive same-style segments.
        run_start = 0
        run_style = row[0][1]
        run_text = [row[0][0]]
        for i in range(1, field_w):
            glyph, style = row[i]
            if style is run_style:
                run_text.append(glyph)
            else:
                segs.append(Segment("".join(run_text), run_style))
                run_start = i
                run_style = style
                run_text = [glyph]
        segs.append(Segment("".join(run_text), run_style))

        right_pad = width - off_x - field_w
        if right_pad > 0:
            segs.append(Segment(self._blank(right_pad), sprites.FIELD_BG))
        return Strip(segs, width)


# ---- status panel -------------------------------------------------------


class StatusPanel(Static):
    """Side panel with score / high score / lives / wave / alive count."""

    def __init__(self, engine: Engine) -> None:
        super().__init__()
        self.engine = engine
        self.border_title = "STATUS"
        self._last_snapshot: tuple | None = None

    def refresh_panel(self) -> None:
        snap = self.engine.snapshot()
        key = (snap["score"], snap["high_score"], snap["lives"],
               snap["wave"], snap["alive_invaders"],
               snap["shield_cells_intact"], snap["paused"],
               snap["game_over"])
        if key == self._last_snapshot:
            return
        self._last_snapshot = key
        t = Text()
        t.append("Score     ", style="bold")
        t.append(f"{snap['score']:>8,}\n", style="bold rgb(240,200,100)")
        t.append("High      ", style="bold")
        t.append(f"{snap['high_score']:>8,}\n", style="bold rgb(240,200,100)")
        t.append("\n")
        t.append("Lives     ", style="bold")
        hearts = "♥ " * snap["lives"] if snap["lives"] > 0 else "—"
        t.append(f"{hearts:>8}\n", style="rgb(240,120,90)")
        t.append("Wave      ")
        t.append(f"{snap['wave']:>8}\n", style="bold rgb(120,210,230)")
        t.append("\n")
        t.append("Invaders  ")
        t.append(f"{snap['alive_invaders']:>8}\n", style="rgb(230,230,240)")
        t.append("Shields   ")
        t.append(f"{snap['shield_cells_intact']:>8}\n", style="rgb(90,210,100)")
        t.append("March     ")
        t.append(f"{snap['march_period']:>8}\n", style="dim")
        t.append("\n")
        if snap["game_over"]:
            t.append("  GAME OVER  \n", style="bold white on rgb(180,40,40)")
            t.append("press [bold]n[/] for new game\n", style="dim")
        elif snap["paused"]:
            t.append("  PAUSED  \n", style="bold black on rgb(240,200,100)")
        else:
            t.append("← → move\n", style="dim")
            t.append("space fire\n", style="dim")
            t.append("p pause · s sound\n", style="dim")
            t.append("? help · q quit\n", style="dim")
        self.update(t)


class FlashBar(Static):
    def set_message(self, msg: str) -> None:
        self.update(Text.from_markup(msg))


# ---- app ---------------------------------------------------------------


class InvadersApp(App):
    CSS_PATH = "tui.tcss"
    TITLE = "Space Invaders — Terminal"

    BINDINGS = [
        Binding("q", "quit", "Quit"),
        Binding("n", "new_game", "New"),
        Binding("s", "toggle_sound", "Sound"),
        Binding("question_mark", "help", "Help"),
        # Priority so the PauseScreen modal doesn't swallow them.
        Binding("p", "pause", "Pause", priority=True),
        Binding("escape", "pause", "Pause", show=False, priority=True),
        # Movement / fire — priority so side-panel / scrollable widgets
        # don't eat them.
        Binding("left",  "move(-1)", "←", show=False, priority=True),
        Binding("right", "move(1)",  "→", show=False, priority=True),
        Binding("h",     "move(-1)", "h", show=False, priority=True),
        Binding("l",     "move(1)",  "l", show=False, priority=True),
        Binding("space", "fire",     "fire", show=False, priority=True),
        Binding("f",     "fire",     "fire", show=False, priority=True),
    ]

    # Sim tick period — base cadence at which engine.tick() is called.
    SIM_TICK = 0.060
    # Animation frame period — drives sprite-swap cadence.
    ANIM_TICK = 0.160

    def __init__(self) -> None:
        super().__init__()
        self._state = state_mod.load()
        self.engine = Engine()
        self.engine.high_score = int(self._state.get("high_score", 0))
        self.sounds = Sounds(enabled=bool(self._state.get("sound_enabled", False)))
        self.field_view = FieldView(self.engine)
        self.status_panel = StatusPanel(self.engine)
        self.flash_bar = FlashBar(" ", id="flash-bar")
        # Engine → sound wiring
        self.engine.on("fire_player",      lambda: self.sounds.play("fire"))
        self.engine.on("invader_killed",   lambda inv: self.sounds.play("hit"))
        self.engine.on("ufo_killed",       lambda u: self.sounds.play("ufo_hit"))
        self.engine.on("player_hit",       lambda: self.sounds.play("explode"))
        self.engine.on("wave_clear",       lambda: self.sounds.play("wave"))
        self.engine.on("game_over",        lambda r: self.sounds.play("game_over"))
        self.engine.on("bonus_life",       lambda: self.sounds.play("ufo"))
        self._game_over_shown = False

    # --- layout --------------------------------------------------------

    def compose(self) -> ComposeResult:
        yield Header(show_clock=False)
        with Horizontal(id="body"):
            with Vertical(id="field-col"):
                yield self.field_view
                yield self.flash_bar
            with Vertical(id="side"):
                yield self.status_panel
        yield Footer()

    async def on_mount(self) -> None:
        self.field_view.border_title = "SECTOR 1"
        self.status_panel.refresh_panel()
        self._update_header()
        self._show_hint()
        # Sim ticks — game state advance.
        self.set_interval(self.SIM_TICK, self._sim_tick)
        # Animation pulse — bumps the sprite frame counter and refreshes
        # the field view, so glyphs cycle even when the sim state is
        # stationary (rare but cleaner).
        self.set_interval(self.ANIM_TICK, self._anim_pulse)

    # --- loops ---------------------------------------------------------

    def _sim_tick(self) -> None:
        """One engine tick → refresh visuals if anything changed."""
        self.engine.tick()
        self.field_view.refresh()
        self.status_panel.refresh_panel()
        self._update_header()
        if self.engine.game_over and not self._game_over_shown:
            self._game_over_shown = True
            self._save_state()
            self._show_game_over()

    def _anim_pulse(self) -> None:
        self.field_view._frame += 1
        self.field_view.refresh()

    # --- actions -------------------------------------------------------

    def action_move(self, dx: str) -> None:
        self.engine.move_cannon(int(dx))

    def action_fire(self) -> None:
        ok = self.engine.fire()
        if ok:
            self.flash_bar.set_message("[dim]firing…[/]")

    def action_pause(self) -> None:
        if self.engine.game_over:
            return
        if not self.engine.paused:
            self.engine.toggle_pause()
            self.status_panel.refresh_panel()
            self.push_screen(PauseScreen(), lambda _r: self._resume_pause())
        else:
            # Paused → dismiss the PauseScreen; its push_screen callback
            # (`_resume_pause`) flips the engine back and refreshes UI.
            # Use `dismiss()` (not `pop_screen`) so the callback fires.
            if isinstance(self.screen, PauseScreen):
                self.screen.dismiss(None)
            else:
                # Defensive: engine claims paused but PauseScreen is
                # gone (shouldn't happen). Resume directly.
                self._resume_pause()

    def _resume_pause(self) -> None:
        if self.engine.paused:
            self.engine.toggle_pause()
        self.status_panel.refresh_panel()
        self.flash_bar.set_message("[dim]resumed[/]")

    def action_new_game(self) -> None:
        # Preserve high score across restart.
        self.engine.restart()
        self.engine.high_score = int(self._state.get("high_score", 0))
        self._game_over_shown = False
        # Close any lingering modal (pause / game-over).
        while len(self.screen_stack) > 1:
            self.pop_screen()
        self.field_view.refresh()
        self.status_panel.refresh_panel()
        self.flash_bar.set_message("[bold green]NEW GAME[/]")
        self._update_header()

    def action_toggle_sound(self) -> None:
        if not self.sounds.available:
            self.flash_bar.set_message(
                "[red]no audio player[/] (install paplay / aplay / afplay)"
            )
            return
        on = self.sounds.toggle()
        self._state["sound_enabled"] = on
        state_mod.save(self._state)
        self.flash_bar.set_message(
            f"[bold {'green' if on else 'yellow'}]sound {'on' if on else 'off'}[/]"
        )

    def action_help(self) -> None:
        # If already on a modal, no-op (avoid double-stack).
        if len(self.screen_stack) > 1:
            return
        self.push_screen(HelpScreen())

    # --- helpers -------------------------------------------------------

    def _save_state(self) -> None:
        new_high = state_mod.record_high_score(self._state, self.engine.score)
        self._state["sound_enabled"] = self.sounds.enabled
        state_mod.save(self._state)
        self._new_high = new_high

    def _show_game_over(self) -> None:
        new_high = getattr(self, "_new_high", False)
        def _after(choice: str | None) -> None:
            if choice == "new":
                self.action_new_game()
            elif choice == "quit":
                self.exit()
            # None = modal dismissed without choice (shouldn't normally
            # happen). Leave the player on the dead field; they can
            # press n or q.
        self.push_screen(
            GameOverScreen(
                score=self.engine.score,
                high_score=self.engine.high_score,
                reason=self.engine.game_over_reason or "Game over.",
                new_record=new_high,
            ),
            _after,
        )

    def _update_header(self) -> None:
        s = self.engine.snapshot()
        self.sub_title = (
            f"score {s['score']:,}  ·  hi {s['high_score']:,}  ·  "
            f"lives {s['lives']}  ·  wave {s['wave']}"
        )
        self.field_view.border_title = f"SECTOR {s['wave']}"

    def _show_hint(self) -> None:
        self.flash_bar.set_message(
            "[dim]← → move · space fire · p pause · ? help[/]"
        )


# ---- RL hooks ----------------------------------------------------------

from . import rl_hooks as _rl_hooks  # noqa: E402


def _app_game_state_vector(self):
    return _rl_hooks.state_vector(self.engine)


def _app_game_reward(self, prev_score: int, prev_alive: bool) -> float:
    prev_lives = getattr(self, "_rl_prev_lives", self.engine.lives)
    prev_go = getattr(self, "_rl_prev_game_over", False)
    r = _rl_hooks.compute_reward(prev_score, prev_lives, prev_go, self.engine)
    self._rl_prev_lives = self.engine.lives
    self._rl_prev_game_over = self.engine.game_over
    return r


def _app_is_terminal(self) -> bool:
    return _rl_hooks.is_terminal(self.engine)


def _app_reset_game(self) -> None:
    self.engine.restart()
    self._rl_prev_lives = self.engine.lives
    self._rl_prev_game_over = False


InvadersApp.game_state_vector = _app_game_state_vector
InvadersApp.game_reward = _app_game_reward
InvadersApp.is_terminal = _app_is_terminal
InvadersApp.reset_game = _app_reset_game


def run() -> None:
    app = InvadersApp()
    try:
        app.run()
    finally:
        # Reset mouse tracking on exit — TUI discipline from simcity-tui.
        import sys
        sys.stdout.write(
            "\033[?1000l\033[?1002l\033[?1003l"
            "\033[?1006l\033[?1015l\033[?25h"
        )
        sys.stdout.flush()
