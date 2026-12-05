---
type: procedure
title: Deploy to the kiosk host
description: Dry run, copy, then switch and inspect each touched view.
tags: [rsync, deployment, tmux]
sources:
  - id: s1
    resource: rsync.sh
  - id: s2
    resource: kioskctl
  - id: s3
    resource: deploy-btop-config.sh
generated:
  by: kiosk maintainers
  at: 2026-12-04T21:25:00+01:00
status: draft
---

# Copy

`./rsync.sh` copies the runtime to `$KIOSK_HOST:~/scripts/kiosk/` with `rsync -av` and **without** `--delete`, so host-only files survive. It excludes git and agent folders, bytecode, tests, `data/`, `lab/`, `Makefile`, `.env`, `*.local.*`, `.venv/` and the publication files (docs, README, LICENSE, `scripts/`, agent instructions). A file removed from the repository stays on the host until removed by hand.[^s1]

For a faithful dry run, put a shim named `rsync` first in `PATH` that runs `/usr/bin/rsync -n -i "$@"`, then run `./rsync.sh` itself, with and without `-c`. The exclusions stay those of the script. After the copy, the same checksum dry run must list nothing.[^s1]

# Activate

1. For each touched view: `ssh -T <kiosk host> '~/scripts/kiosk/kioskctl switch <view>'`.
2. Check that the panes are alive and show data: `tmux list-panes -t kiosk -F '#{pane_dead} #{pane_height} #{pane_start_command}'` and `tmux capture-pane -p -t kiosk`. A zero exit code is not enough.
3. Finish on the view that should stay on screen.
4. Restart the control API only when `kiosk-control.py` or its unit changed: `systemctl --user restart kiosk-control.service`.[^s2]

# btop configuration

`deploy-btop-config.sh` is a separate, destructive action. It overwrites `~/.config/btop/btop_small.conf` locally and on the remote hosts, and adapts the theme path for Homebrew on the macOS host. It makes no backup; btop may also rewrite its config on exit.[^s3]

[^s1]: Target, options and exclusions.
[^s2]: Switch and status.
[^s3]: Config copy per host.
