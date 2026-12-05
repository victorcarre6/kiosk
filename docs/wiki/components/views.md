---
type: component
title: Views
description: Layout and data source of the live, resources, logs and health views.
tags: [views, tmux, ctop, btop]
sources:
  - id: s1
    resource: kiosk-live.sh
  - id: s2
    resource: kiosk-resources.sh
  - id: s3
    resource: kiosk-logs.sh
  - id: s4
    resource: kiosk-health.sh
  - id: s5
    resource: tests/tdd/test_kiosk_smoke.py
  - id: s6
    resource: .env.example
generated:
  by: kiosk maintainers
  at: 2026-12-04T21:20:00+01:00
status: draft
---

# Hosts by role

| Setting | Role |
| --- | --- |
| `KIOSK_HOST` | runs the tmux session, local ctop and btop |
| `KIOSK_DOCKER_HOST` | remote Docker host: ctop and logs in Live, btop in Resources |
| `KIOSK_OPTIONAL_HOST` | optional Linux host: btop and logs in Live when it answers, btop in Resources |
| `KIOSK_MAC_HOST` | macOS host with Homebrew btop, shown in Resources |

Remote panes use non-interactive SSH (`BatchMode=yes`) with a 3 s connection timeout. The timeout bounds the connection, not the stream; there is no automatic reconnection.[^s1][^s2][^s6]

# Layouts

| View | Panes |
| --- | --- |
| `live` | local ctop (10 rows), remote Docker ctop (16 rows), filtered Docker logs; when the optional host answers, logs take 20 rows and its btop takes the rest |
| `resources` | 2×2 btop grid: optional host and macOS host on top, local host and Docker host below |
| `logs` | one full-width pane: centralized log file reader |
| `health` | one full-width pane: Textual dashboard |

Live probes the optional host once per build (`ssh … true`, 2 s timeout). Resources stores pane ids before splitting, so targets stay stable when tmux renumbers panes. The smoke tests check these heights and the minimum 60×48 Resources quadrant at 128×113.[^s1][^s2][^s5]

# Health builder

The Health builder validates, with the very interpreter it hands to tmux, that Textual imports and that `kiosk-status.py` loads. Only then does it create the window, passing `KIOSK_OMPHALOS_URL` with `new-window -e`. It prefers the dedicated venv `~/.local/share/kiosk/health-venv`, then `python3`.[^s4]

See [Health view](/components/health-view.md) and [Log readers](/components/log-readers.md).

[^s1]: Live builder and optional host probe.
[^s2]: Resources commands and splits.
[^s3]: Logs builder.
[^s4]: Health builder checks and interpreter choice.
[^s5]: Layout assertions.
[^s6]: Settings and their roles.
