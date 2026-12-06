---
type: procedure
title: Capture screenshots
description: SVG captures of the four views, Health on synthetic data, tmux views from a running kiosk anonymized before rendering, then rasterized to PNG for the README.
tags: [screenshots, svg, png, playwright, textual, rich, tmux, anonymization]
sources:
  - id: s1
    resource: scripts/capture.py
  - id: s2
    resource: docs/screenshots/live-dark.svg
  - id: s3
    resource: scripts/rasterize.py
generated:
  by: kiosk maintainers
  at: 2026-12-06T16:40:00+01:00
status: draft
---

# Command

`make screenshots PYTHON=.venv/bin/python` rewrites `health-dark` (128×113) and `health-compact-dark` (80×24) in `docs/screenshots/`. It uses no network and no real host; running it twice gives identical files.[^s1]

`make screenshots-host PYTHON=.venv/bin/python` also captures `live-dark`, `resources-dark` and `logs-dark` from the running kiosk at `KIOSK_HOST`. It switches each view over SSH, waits for the panes to draw, then switches back to the view shown before. The `-dark` suffix follows the shared screenshot naming; Kiosk has a single dark palette.[^s1]

Both targets then run `scripts/rasterize.py` with `PLAYWRIGHT_PYTHON` (default `PYTHON`), a Python that has Playwright and its Chromium. It writes a PNG beside every SVG of `docs/screenshots/`; the README shows the PNG files. Without the kiosk host, `$(PLAYWRIGHT_PYTHON) scripts/rasterize.py` alone re-renders the committed SVGs.[^s3]

# How it works

- **Health**: the app runs in Textual's `run_test` after a synthetic history (nominal, burst, recovery, incident) has been polled with a frozen clock, then `export_screenshot` writes the SVG.
- **PNG**: Chromium opens each SVG with a viewport at its `viewBox` size and screenshots the `svg` element. Requests to the Fira Code CDN that Rich declares are aborted, so the text uses the system monospace font and no network is needed.[^s3]
- **Live, Resources, Logs**: `capture-pane` on the kiosk host only captures one pane, so the script rebuilds the window on a grid from each pane's position and size, and treats uncovered cells as borders. Rich then exports the SVG.[^s1]
- **Anonymization**: before rendering, every tmux output goes through the literal replacements of `capture.local.toml` (table `[replace]`, git-ignored like every `*.local.*` file). Each replacement must keep the length of the original, so ctop columns and btop boxes stay aligned; the script refuses an uneven table. List host names, addresses (pad a `192.0.2.x` value with spaces), home paths, unpublished project names and interface names that embed a MAC address.[^s1]

# Pitfalls

- `capture-pane` drops trailing empty lines: pad each pane to its height.
- Merge runs of equal style before export, or Rich emits one SVG element per character; Live went from 1.6 MB to 46 KB.
- A token can be split by an ANSI style change. Check the result on the text rebuilt from the SVG (runs grouped by line), not only on the raw capture, then look at each image.[^s1][^s2]
- The Rich and Textual SVGs have a `viewBox` but no `width` or `height`: rendered without a matching viewport, they fill the default 1280×720 page, shrunk and letterboxed.[^s3]
- The views are portrait (1580 px wide, 2807 to 3368 px tall). In a two-column README table they fall to about 5 px of text; full width, about 11 px.[^s3]

[^s1]: Capture script, host capture and replacement table checks.
[^s2]: Resulting Live capture.
[^s3]: Rasterization to PNG and the README layout check at GitHub width.
