---
type: procedure
title: Capture screenshots
description: Reproducible SVG captures of the four views on synthetic data.
tags: [screenshots, svg, textual, rich, tmux]
sources:
  - id: s1
    resource: scripts/capture.py
  - id: s2
    resource: docs/screenshots/live-dark.svg
generated:
  by: kiosk maintainers
  at: 2026-12-04T21:25:00+01:00
status: draft
---

# Command

`make screenshots PYTHON=.venv/bin/python` rewrites `docs/screenshots/` with `health-dark` (128×113), `health-compact-dark` (80×24), `live-dark`, `resources-dark` and `logs-dark`; the `-dark` suffix follows the shared screenshot naming, Kiosk has a single dark palette. It uses no network and no real host. Running it twice gives identical files.[^s1]

# How it works

- **Health**: the app runs in Textual's `run_test` after a synthetic history (nominal, burst, recovery, incident) has been polled with a frozen clock, then `export_screenshot` writes the SVG.
- **Live, Resources, Logs**: the tmux test bench with doubles that print synthetic ctop, btop and Docker logs, and three fictional project log files. `capture-pane` only captures one pane, so the script rebuilds the window on a grid from each pane's position and size, and treats uncovered cells as borders. Rich then exports the SVG.[^s1]

# Pitfalls

- `capture-pane` drops trailing empty lines: pad each pane to its height.
- Merge runs of equal style before export, or Rich emits one SVG element per character; Live went from 1.6 MB to 46 KB.
- Concurrent log streams interleave at random. Use one container per host, staggered starts, and wait for the expected number of lines before capturing.[^s1][^s2]

[^s1]: Capture script, doubles and readiness checks.
[^s2]: Resulting Live capture.
