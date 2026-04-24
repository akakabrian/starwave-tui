"""Invader sprites + pre-parsed styles.

Each invader renders as a single cell — the iconic arcade sprites are
16 pixels wide, far too large for 1-cell-per-invader text. We pick
1-wide Unicode glyphs that *read* as each invader type and animate a
2-frame march by swapping between `{glyph}` variants on the fleet's
step cadence.

Palette follows the arcade's CRT overlay (the original game was a B&W
monitor with coloured gels taped over zones). We just assign per-row
colours that read well on a near-black terminal.
"""
from __future__ import annotations

from rich.style import Style


# Per-kind 2-frame sprites. Single-cell glyphs.
#   octopus: upside-down T / Y vibe — plays on the arcade octopus shape
#   crab:    pinchy outline
#   squid:   pointy head
SPRITE_FRAMES: dict[str, tuple[str, str]] = {
    "octopus": ("Ψ", "Ж"),
    "crab":    ("Ж", "Ψ"),
    "squid":   ("Y", "Ϋ"),
}

# Fallback 1-cell glyph if a kind isn't in the table.
DEFAULT_SPRITE = "░"


# Per-kind foreground colour. Matches the arcade's colour-gel overlay:
#   top rows (octopus) — white
#   mid rows (crab)    — cyan
#   bot row  (squid)   — bright green
_PALETTE = {
    "octopus": "rgb(230,230,240)",
    "crab":    "rgb(120,210,230)",
    "squid":   "rgb(90,230,120)",
}

# Pre-parsed styles — Style.parse() is measurable when called per-cell.
INV_STYLE: dict[str, Style] = {
    k: Style.parse(f"bold {v}") for k, v in _PALETTE.items()
}

# Cannon — cyan block. Two frames used for the death explosion animation.
CANNON_STYLE = Style.parse("bold rgb(80,210,230)")
CANNON_DEAD_STYLE = Style.parse("bold rgb(240,120,60)")
CANNON_SPRITE = ("▄", "█", "▄")   # 3-cell drawn

# Shield cells — green, dimmed slightly as they take damage. We don't
# actually model damage levels here (the shield grid is binary
# brick/gap), but we can vary intensity across cells by row for a
# worn look.
SHIELD_STYLE = Style.parse("bold rgb(90,210,100)")
SHIELD_GLYPH = "▓"

# UFO — magenta, 2 glyphs wide but rendered as one cell for grid
# alignment. Alt frame for the march.
UFO_STYLE = Style.parse("bold rgb(240,120,220)")
UFO_FRAMES = ("◉", "◎")
UFO_DEAD_STYLE = Style.parse("bold rgb(255,220,80)")

# Player bullet — bright yellow vertical tick.
PLAYER_BULLET_STYLE = Style.parse("bold rgb(255,240,120)")
PLAYER_BULLET_GLYPH = "|"

# Invader bullet — 4-frame rotating glyph so it reads as wiggling.
INVADER_BULLET_STYLE = Style.parse("bold rgb(240,120,90)")
INVADER_BULLET_FRAMES = ("│", "╱", "─", "╲")

# Explosion — 3-frame puff that decays by remaining-ticks.
EXPLOSION_STYLE = Style.parse("bold rgb(255,180,60)")
EXPLOSION_FRAMES = ("·", "✦", "✶", "✹", "✷", "✴")

# Starfield background — very sparse, dim.
STAR_STYLE = Style.parse("rgb(70,70,90)")
STAR_GLYPH = "·"

# Field background — nearly black, used for empty cells.
FIELD_BG = Style.parse("on rgb(8,8,14)")
FIELD_BG_BLANK = " "


def sprite_for(kind: str, frame: int) -> str:
    """Return the appropriate march-frame glyph for an invader kind."""
    frames = SPRITE_FRAMES.get(kind)
    if frames is None:
        return DEFAULT_SPRITE
    return frames[frame & 1]


def star_at(x: int, y: int) -> bool:
    """Deterministic sparse-star density via prime hash. ~0.4%."""
    return (x * 7 + y * 13 + x * y * 3) % 241 == 0
