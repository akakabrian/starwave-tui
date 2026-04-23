# space-invaders-tui

Terminal **Space Invaders** — clean-room tribute to Taito's 1978 arcade
classic, built with [Textual](https://textual.textualize.io/).

Features:

- Authentic 11×5 invader fleet with column-by-column step march
- **The iconic speed-up-as-you-kill quirk** — fewer invaders ≈ faster
  march, minimum 3-tick period at 1 invader
- Edge-aware direction flip + descend
- 4 destructible shield bunkers (per-cell ASCII erosion)
- Periodic UFO mystery ship for bonus points (50 / 100 / 150 / 300)
- One-bullet-on-screen player fire (classic arcade rule)
- Bullet-bullet collision (shoot invader fire out of the air)
- 3 lives + bonus at 1000 + respawn lockout
- Wave progression — cleared fleet respawns lower, bullets faster
- Score / lives / wave counter / persistent high score
- Synth sounds (off by default, toggle with `s`)
- Pause + help + game-over modal screens
- QA harness with 29 scenarios via Textual `Pilot`

See `DECISIONS.md` for design rationale and the clean-room licensing stance.

## Run

```bash
make all      # create venv, install
make run      # launch the game
make test     # run the full QA suite
make perf     # benchmark baseline
```

Or directly: `python space_invaders.py`.

## Controls

| key | action |
|---|---|
| ← → or h / l | move cannon |
| space or f | fire |
| p or escape | pause |
| n | new game (at GAME OVER) |
| s | toggle sound |
| ? | help |
| q | quit |

## License

MIT for our code (see `LICENSE` — coming soon) — clean-room
reimplementation. "Space Invaders" remains the property of Taito
Corporation / Square Enix. See `NOTICE`.
