"""Modal screens — help, pause, game-over.

Per the tui-game-build skill: priority=True App bindings (movement
arrows, fire) beat ModalScreen bindings. We stick to non-conflicting
keys inside modals (`q`, `n`, `escape`, letters).

Textual 8+ warning: `Static(rich_text_object, id=...)` can crash the
compositor mid-render. Pass a markup string to `super().__init__` and
use markup for inline styling.
"""
from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Static


HELP_TEXT = (
    "[bold rgb(240,200,100)]SPACE INVADERS — terminal edition[/]\n\n"
    "[bold]Goal[/]  wipe out the 5×11 invader fleet before they\n"
    "       reach the Earth or destroy your 3 cannons.\n\n"
    "[bold]Keys[/]\n"
    "  ← →  or h / l     move cannon\n"
    "  space / f         fire (one bullet on-screen)\n"
    "  p / escape        pause\n"
    "  n                 new game (at GAME OVER)\n"
    "  s                 toggle synth sounds\n"
    "  ?                 toggle this help\n"
    "  q                 quit\n\n"
    "[bold]Scoring[/]\n"
    "  squid  [rgb(90,230,120)]Y[/]  bottom row   30\n"
    "  crab   [rgb(120,210,230)]Ж[/]  mid rows     20\n"
    "  octopus [rgb(230,230,240)]Ψ[/]  top rows     10\n"
    "  UFO    [rgb(240,120,220)]◉[/]  periodic   50/100/150/300\n\n"
    "[bold]Classic quirks[/]  the fleet speeds up as you kill\n"
    "invaders (1 left ≈ 15× faster than 55). Shields erode\n"
    "per-cell from both sides. Bonus cannon at 1000.\n\n"
    "[dim]press any key to dismiss[/]"
)


class HelpScreen(ModalScreen[None]):
    """Help overlay — any key dismisses."""

    BINDINGS = [
        Binding("escape", "dismiss", "close"),
        Binding("q", "dismiss", "close"),
        Binding("question_mark", "dismiss", "close"),
    ]

    def compose(self) -> ComposeResult:
        with Vertical(id="help-body"):
            yield Static(HELP_TEXT, id="help-content")

    def on_key(self, event) -> None:
        self.dismiss(None)


class PauseScreen(ModalScreen[None]):
    """Pause overlay. Dismissal is driven by the App's ``action_pause``
    (bound to ``p`` / ``escape``) — NOT by modal-local bindings.

    Why: priority=True app bindings (``space``, arrows) cannot be
    overridden by a modal, and app bindings that happen to match modal
    bindings fire *twice* (modal dismiss → _resume_pause callback →
    then app action_pause re-enters and re-pauses). Funnelling all
    pause toggling through App.action_pause keeps the state machine
    linear."""

    def compose(self) -> ComposeResult:
        with Vertical(id="pause-body"):
            yield Static(
                "[bold rgb(240,200,100)]— PAUSED —[/]\n\n"
                "[dim]press p or escape to resume[/]",
                id="pause-content",
            )


class GameOverScreen(ModalScreen[str]):
    """Game over — explicit `n` = new game, `q` = quit, anything else
    stays on the screen (no accidental resume by pressing arrows).

    Returns a string: "new" or "quit"."""

    BINDINGS = [
        Binding("n", "new_game", "new game"),
        Binding("q", "quit_game", "quit"),
        Binding("escape", "quit_game", "quit"),
    ]

    def __init__(self, score: int, high_score: int, reason: str,
                 new_record: bool) -> None:
        super().__init__()
        self._score = score
        self._high = high_score
        self._reason = reason
        self._new_record = new_record

    def compose(self) -> ComposeResult:
        record = (" [bold rgb(255,240,120)]NEW HIGH SCORE![/]\n"
                  if self._new_record else "\n")
        with Vertical(id="gameover-body"):
            yield Static(
                f"[bold rgb(240,90,90)]GAME OVER[/]\n"
                f"[dim]{self._reason}[/]\n\n"
                f"Final score: [bold rgb(240,200,100)]{self._score:,}[/]\n"
                f"High score:  [bold rgb(240,200,100)]{self._high:,}[/]\n"
                f"{record}\n"
                f"press [bold]n[/] for a new game · [bold]q[/] to quit",
                id="gameover-content",
            )

    def action_new_game(self) -> None:
        self.dismiss("new")

    def action_quit_game(self) -> None:
        self.dismiss("quit")
