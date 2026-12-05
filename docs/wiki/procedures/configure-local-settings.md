---
type: procedure
title: Configure local settings
description: Hosts, Omphalos URL and log root kept out of the code in a git-ignored .env.
tags: [configuration, env, tmux]
sources:
  - id: s1
    resource: .env.example
  - id: s2
    resource: kiosk-env.sh
  - id: s3
    resource: kiosk-health.sh
  - id: s4
    resource: tests/tdd/test_kiosk_config.py
generated:
  by: kiosk maintainers
  at: 2026-12-04T21:25:00+01:00
status: draft
---

# Steps

1. `cp .env.example .env` next to the scripts, then set the four host roles, `KIOSK_OMPHALOS_URL`, `KIOSK_LOG_ROOT` and `KIOSK_LOG_REQUIRE_MOUNT`. Hosts are SSH targets: aliases from `~/.ssh/config` work.
2. `chmod 600 .env`. The file is git-ignored and excluded from `rsync.sh`: copy it once to the kiosk host (`scp -p`).
3. The control token is separate: it lives in `~/.config/kiosk/control.env` on the kiosk host, read by the systemd unit.[^s1]

# How it is loaded

`kiosk-env.sh` sources `KIOSK_ENV_FILE`, or the `.env` next to the scripts, with `set -a`. Every script then checks its own settings with `: "${VAR:?copy .env.example to .env}"` before acting; the Python entry points exit with the same message. The file is sourced after the caller's environment and wins over it: to use another configuration, point `KIOSK_ENV_FILE` to it. Tests set `KIOSK_ENV_FILE=/nonexistent/.env` so a local `.env` never leaks into them.[^s2][^s4]

# Pitfall: tmux panes

A command started by `tmux new-window` or `split-window` gets the tmux server environment, not the builder's. Kiosk handles this in three ways. Hosts are expanded into the pane command when the pane is built. Pane scripts such as `all-logs.sh` and `central-logs.sh` source `kiosk-env.sh` themselves. The Health builder passes `KIOSK_OMPHALOS_URL` with `new-window -e`, which needs tmux 3.0 or later.[^s3]

[^s1]: Settings, roles and public placeholder values.
[^s2]: Loader.
[^s3]: URL handed to the Health pane.
[^s4]: Loading, default path, example values and named errors.
