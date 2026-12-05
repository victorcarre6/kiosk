---
type: component
title: Control API
description: Authenticated HTTP relay that lets a dashboard switch views without access to the tmux socket.
tags: [http, api, systemd, security]
sources:
  - id: s1
    resource: kiosk-control.py
  - id: s2
    resource: kiosk-control.service
  - id: s3
    resource: tests/tdd/test_kiosk_http_contract.py
  - id: s4
    resource: tests/tdd/test_kiosk_control.py
generated:
  by: kiosk maintainers
  at: 2026-12-04T21:20:00+01:00
status: draft
---

# Privilege boundary

`kiosk-control.py` runs as the user that owns the tmux session, as a systemd user service. A containerized dashboard calls this relay instead of mounting the tmux socket. The service reads `%h/.config/kiosk/control.env`, outside the repository, and restarts 2 s after a failure.[^s1][^s2]

# Contract

| Request | Result |
| --- | --- |
| `GET /status` | `{"view": …}` from `kioskctl status` |
| `POST /view` with `{"view": "<live\|health\|resources\|logs>"}` | `{"view": …}` from `kioskctl switch` |
| unknown path | 404 |
| missing or wrong bearer token | 401 |
| POST without `application/json` | 415 |
| invalid length (over 1024 bytes), malformed JSON, non-string or unknown view | 400 |
| `kioskctl` failure or timeout | 502 |

The bearer token is compared with `hmac.compare_digest`, and the server refuses to start without `KIOSK_CONTROL_TOKEN`. Responses carry `Cache-Control: no-store`. Other settings: `KIOSK_CONTROL_HOST` (default `0.0.0.0`), `KIOSK_CONTROL_PORT` (8765) and `KIOSK_CONTROL_COMMAND`. There is no TLS: keep the port on a trusted network or behind a proxy.[^s1][^s3]

# Execution

`kioskctl` runs from an argument list, without a shell, with a 20 s timeout. Concurrent requests are serialized by the `flock` inside `kioskctl`. An HTTP timeout does not roll back a switch already in progress, so a client should read `/status` after a timeout.[^s1][^s4]

[^s1]: Handler, validation, run_kioskctl and main.
[^s2]: User unit.
[^s3]: HTTP contract tests: routes, auth, sizes, types, errors.
[^s4]: Argument list and builder rollback tests.
