---
type: component
title: Session and view switching
description: One persistent tmux session, one window per view, switched off-screen without detaching the display.
tags: [tmux, kioskctl, concurrency]
sources:
  - id: s1
    resource: kiosk.sh
  - id: s2
    resource: kioskctl
  - id: s3
    resource: tests/tdd/test_kiosk_smoke.py
generated:
  by: kiosk maintainers
  at: 2026-12-04T21:20:00+01:00
status: draft
---

# Bootstrap

`kiosk.sh [view]` defaults to `live`. When the `kiosk` session is missing, it creates it detached with a `bootstrap` window sized from `tput` (fallback 80×50). It then calls `kioskctl switch`, hides the status bar and attaches the terminal. Under Foot it attaches with the `RGB` client feature so that true colors survive tmux.[^s1]

# Switch protocol

`kioskctl switch <view>` accepts `live`, `health`, `resources` and `logs`, and requires an existing session:[^s2]

1. Take a per-user `flock` on `/tmp/kiosk-$UID.lock`: one switch at a time.
2. Set the Foot font size for the view (compact for `resources`, readable otherwise).
3. Run the builder `kiosk-<view>.sh` with `KIOSK_SESSION` and `KIOSK_WINDOW=next-<pid>`: it builds a detached window. If the builder fails, the candidate window is killed and the previous view stays on screen.
4. Select the new window and move every attached client to it.
5. Kill the other windows, rename the new one and publish `KIOSK_VIEW` in the tmux environment.

`kioskctl status` prints `KIOSK_VIEW`, or `unknown`. It is not a process health probe.[^s2]

# Invariants

- Pane commands are passed directly to `new-window` or `split-window`: no keystrokes are sent to an interactive shell, so no shell banner and no race with the prompt.[^s1][^s2]
- After a successful switch, only one view consumes resources. Old and new windows briefly overlap while the new one is built.
- `remain-on-exit on` keeps a pane whose command exited on screen. A switch that returns 0 does not prove that every pane is alive: check `#{pane_dead}` and the pane content.
- The smoke tests check that the attached client survives every switch and that a failing builder leaves the previous window and client untouched.[^s3]

[^s1]: Session creation, status bar and attach.
[^s2]: validate_view, show_status and switch_view.
[^s3]: Switch, rollback and client continuity on an isolated tmux server.
