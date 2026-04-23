# DOGFOOD — space-invaders

_Session: 2026-04-23T12:59:26, driver: pty, duration: 3.0 min_

**PASS** — ran for 2.1m, captured 27 snap(s), 2 milestone(s), 0 blocker(s), 0 major(s).

## Summary

Ran a rule-based exploratory session via `pty` driver. Found no findings worth flagging. Game reached 157 unique state snapshots. Captured 2 milestone shot(s); top candidates promoted to `screenshots/candidates/`.

## Findings

### Blockers

_None._

### Majors

_None._

### Minors

_None._

### Nits

_None._

### UX (feel-better-ifs)

_None._

## Coverage

- Driver backend: `pty`
- Keys pressed: 919 (unique: 58)
- State samples: 168 (unique: 157)
- Score samples: 157
- Milestones captured: 2
- Phase durations (s): A=81.7, B=23.4, C=18.1
- Snapshots: `/home/brian/AI/projects/tui-dogfood/reports/snaps/space-invaders-20260423-125721`

Unique keys exercised: +, ,, -, ., /, 0, 1, 2, 3, 4, 5, :, ;, =, ?, H, R, [, ], a, b, backspace, c, ctrl+l, d, delete, down, end, enter, escape, f1, f2, h, home, j, k, l, left, m, n ...

## Milestones

| Event | t (s) | Interest | File | Note |
|---|---|---|---|---|
| first_input | 0.5 | 0.0 | `space-invaders-20260423-125721/milestones/first_input.txt` | key=right |
| first_score_gain | 3.4 | 0.0 | `space-invaders-20260423-125721/milestones/first_score_gain.txt` | 0 → 30 |
