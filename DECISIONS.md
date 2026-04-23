# space-invaders-tui — Design Decisions

Clean-room terminal port of Taito's 1978 arcade classic **Space Invaders**
(Tomohiro Nishikado). Records the judgment calls made during construction
so future readers understand why this diverges from the simcity-tui /
karateka-tui / 2048-tui reference layouts.

## 1. Licensing — clean-room reimplementation, no vendored assets

Space Invaders is Taito IP and has never been open-sourced. We do not
vendor any commercial assets (sprite sheets, ROM dumps, wave data, audio)
from the original arcade PCB or any subsequent port.

**Approach:** clean-room reconstruction from publicly documented design
(arcade service manuals, the Computer Archeology TI Invaders annotated
disassembly, Chris Cantrell's and others' public Space Invaders write-ups,
MAME source-level notes on the behavior — all consulted as design
reference, not code). The game loop, AI, scoring, shield grammar, and
mystery-ship cadence are **re-derived** — we make a game in the *shape*
of Space Invaders the way karateka-tui is in the shape of Karateka.
Where the original design has become cultural shorthand (11×5 grid,
column-by-column march, speed-up-as-you-kill, 4 shields, periodic UFO),
we keep the beats because they're the iconic reference, but the
implementation — every character in this repo — is our own.

**Consequence:** no `vendor/` binary. `make bootstrap` is a no-op with a
note. License: MIT (our code is original). A `NOTICE` file credits Taito
and Nishikado as the source of the design inspiration.

## 2. Engine model — native Python, tick-driven

No SWIG, no subprocess, no external engine. The rules are small
(a ~70-unit fleet, one player ship, bullets, shields, a UFO) and a pure
Python implementation keeps snapshots, determinism, and QA trivial —
the same call we made for karateka-tui.

**Core loop:** `Engine.tick()` advances one simulation step. The base
tick rate is 60 ms, but the tick method itself is called at a fixed
60 ms cadence — the *march* runs on a separate "march counter" that
counts down between fleet-step events, and the **counter is recomputed
from alive-count every step** (see §4).

## 3. Playfield — 11×5 invaders, 4 shields, 1 cannon

Matches the arcade: 5 rows × 11 columns = 55 invaders. Rows from bottom
to top are types `SQUID` (row 0), `CRAB` (rows 1–2), `OCTOPUS`
(rows 3–4). Point values: squid 30, crab 20, octopus 10 (arcade
convention — bottom rows worth more because they're the last alive).

The playfield is 56 cells wide by 32 tall (matching a 224×256 pixel CRT
at 4:1 horizontal / 8:1 vertical compression for text). Shields sit at
y=24 in 4 evenly-spaced slots. The cannon moves along y=28; the "floor"
(invader-reaches-game-over line) is y=26.

## 4. The iconic speed-up-as-you-kill quirk

**Non-negotiable.** The original arcade behavior emerged as a CPU
limitation: the 8080 redrew one invader per frame, so 55 invaders
updated at ~1 Hz and 1 invader updated at ~55 Hz. We reproduce the
*effect* without the hack: each engine tick decrements a `march_timer`
by 1, and when it hits 0 the fleet takes one column-step (see §5).
The timer is reset to:

    march_period = max(3, int(3 + alive * 0.9))

That puts 55 invaders at ~52-tick period (~3.1 s between steps) and
1 invader at ~3-tick period (~180 ms between steps) — almost exactly
the feel of the original arcade. We clamp at 3 because sub-3 stops
being playable.

## 5. Invader AI — column-by-column step march

The arcade's actual algorithm: on each "step" the fleet moves one
invader by one cell (sweeping left-to-right bottom-to-top within the
fleet each call), and once the *last* invader has moved the fleet
checks whether any live invader touched the playfield edge. If so,
the horizontal direction flips AND every invader descends one row on
the next step-cycle.

For the TUI we preserve the *edge-aware direction flip + descend on
edge* quirk but move the whole fleet in one step per march tick
instead of one invader per tick. Reason: the column-by-column
visual only reads as intended at ≥60 Hz pixel scan; in a text cell
grid it just looks like the fleet teleports. Whole-fleet step gives
the classic "clunk … clunk … clunk" cadence that players recognise.

**Direction flip:** when any live invader's x reaches `0` or the
right wall after a step, we flag `descend_next=True`. On the *next*
step tick, every live invader's y increases by 1 and the horizontal
direction inverts. This preserves the "invaders descend on touch of
wall" rule exactly.

## 6. Bullets — one player bullet + descending invader fire

**Player:** classic one-bullet-on-screen rule. A second fire keypress
before the first bullet exits the top of the screen (or hits) is a
no-op. This is the canonical arcade restriction and a huge part of
the game's tension — do you shoot the UFO or the descending bottom
row?

**Invader fire:** every ~40 ticks a random live invader in the
bottom-most live row of its column fires a descending bullet. Arcade
had three bullet variants (squiggly / plunger / rolling); we render
one but animate its shape at 6 Hz so it reads as 'alien fire'
instead of 'just a bullet'.

**Bullet-bullet collision:** player bullet can shoot invader bullets
out of the air (per arcade). Awarded 0 points but clears the screen.

## 7. Shields — 4 destructible bunkers, per-cell erosion

Each bunker is a 6-wide × 3-tall ASCII fortress drawn from a
template:

```
 ▓▓▓▓
▓▓▓▓▓▓
▓▓  ▓▓
```

Each filled cell is a shield cell. A bullet striking any shield cell
erases that cell. Invader bullets erode from below, player bullets
from above. After enough hits the bunker disappears — real strategic
pressure late-game.

Implementation: a `Shield` is a `list[list[bool]]` 6×3 grid. Collision
tests the cell under the bullet's (x,y) position.

## 8. Mystery ship (UFO) — periodic bonus

Appears from one edge every ~25 s (1500 ticks), sweeps across the top
row, exits off-screen. Hit = score bonus. Arcade scored by obscure
modulo-of-shot-count; we use 50 / 100 / 150 / 300 uniformly weighted
(25% each). Direction alternates each appearance.

The UFO is the game's risk/reward: a big point swing but you must
sacrifice your one-on-screen bullet to hit it — usually while the
fleet's bottom row is pressing.

## 9. Scoring, lives, waves

- Scoring: squid 30, crab 20, octopus 10, UFO 50/100/150/300.
- Lives: start with 3. Bullet hits cannon → explode animation →
  respawn at left edge. 0 lives → GAME OVER.
- Wave clear: kill all 55 → next wave starts with fleet one row lower
  (clamp at y=14 so we don't spawn overlapping the shields). Invader
  base fire rate increments slightly per wave.
- Bonus life at 1000 score — arcade convention (`BONUS` dipswitch).
  Capped at 6 total lives so flash spam doesn't escalate.

## 10. Game over conditions

Either:
1. Invaders reach the floor (any invader at y >= FLOOR_Y=26), OR
2. Player runs out of lives.

Both paths show the same GAME OVER modal; reaching-the-floor adds
"the earth is doomed" flavor text.

## 11. Persistence

Stored in `$XDG_DATA_HOME/space-invaders-tui/state.json`:

    {
      "high_score": 23450,
      "sound_enabled": false
    }

High score is global (no per-wave / per-difficulty slicing — the
original cabinet had one). Autosave on game-over and on every new
high-score. No in-progress save — arcade games don't pause across
sessions; a crashed tab just restarts.

## 12. Stage-7 phases implemented vs skipped

Following the `tui-game-build` skill's phased polish. For
space-invaders-tui we landed:

* **Phase A (UI beauty)** — per-row invader sprite variants with 2-frame
  march animation (`{ }` / `[ ]`), distinct colors per row type, green
  shields, cyan cannon, magenta UFO with dim afterglow. Background is
  near-black with a starfield (~0.3% density prime-hash pattern) so the
  play area reads as space, not a void.
* **Phase D (sound)** — synth tones for move/fire/invader-hit/explosion/
  ufo-appear/ufo-hit, off by default (`s` toggles; `INVADERS_SOUND=1`
  pre-enables). Debounce at 80 ms.
* **Phase E (save/load + stats)** — high-score persistence, HelpOverlay,
  PauseScreen, GameOverScreen modals.
* **Phase F (animation)** — 6 Hz frame counter drives march-frame swap,
  UFO sprite swap, invader-bullet glyph rotation, explosion 3-frame
  puff.

Skipped with rationale:

* **Phase B (budget / graphs / overlays)** — no sim state worth graphing
  in an arcade shooter. Score / wave / lives / high-score are on a
  single right-rail panel; that's all the telemetry the game has.
* **Phase C (agent REST API)** — action space is trivial (left / right /
  fire / pause). If we ever bot it, the engine is importable directly.
  Left as an open future exercise.
* **Phase G (LLM advisor)** — "shoot the alien" doesn't need Claude.

## 13. Keyboard bindings

| key | action |
|---|---|
| ← → or h / l | move cannon |
| space or f | fire |
| p or escape | pause |
| n | new game (at GAME OVER, from pause) |
| s | toggle sound |
| ? | help overlay |
| q | quit |

Arrow keys are `priority=True` on the App so they don't get eaten by
modal screens. Pause / help modals dismiss on any key; game-over
modal has explicit `n` = new game, `q` = quit.

## 14. Reference layout match

Package name `space_invaders_tui`. Files modeled on karateka-tui's
tick-driven engine + 2048-tui's app / tiles / screens / sounds split.
Tests: `qa.py` with Pilot scenarios, `perf.py` with bench targets.
