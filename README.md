# starwave-tui

> Inspired by Space Invaders (1978, Taito). Trademarks belong to their respective owners. Unaffiliated fan project.

Hold the line. Hold your breath.

![Hero](screenshots/hero.svg)
![Gameplay](screenshots/gameplay.svg)

## About
Eleven columns. Five rows. They speed up as you kill them. Destructible shields, UFO bonus runs, wave progression, high scores. Clean-room terminal Space Invaders — the original arcade anxiety loop, rendered in pure ASCII. The aliens never stop. You do, eventually.

## Screenshots
![Hero](screenshots/hero.svg)
![Gameplay](screenshots/gameplay.svg)

## Install & Run
```bash
git clone https://github.com/akakabrian/starwave-tui
cd starwave-tui
make
make run
```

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

## Testing
```bash
make test       # QA harness
make playtest   # scripted critical-path run
make perf       # performance baseline
```

## License
MIT

## Built with
- [Textual](https://textual.textualize.io/) — the TUI framework
- [tui-game-build](https://github.com/akakabrian/tui-foundry) — shared build process
