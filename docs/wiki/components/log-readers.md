---
type: component
title: Log readers
description: Docker log aggregation for Live and the centralized log file reader for Logs.
tags: [logs, docker, nfs]
sources:
  - id: s1
    resource: all-logs.sh
  - id: s2
    resource: log-worker.sh
  - id: s3
    resource: live-logs.sh
  - id: s4
    resource: central-logs.py
  - id: s5
    resource: tests/tdd/test_kiosk_views.py
  - id: s6
    resource: tests/tdd/test_kiosk_config.py
generated:
  by: kiosk maintainers
  at: 2026-12-04T21:20:00+01:00
status: draft
---

# Docker logs (Live)

`all-logs.sh` starts a worker on the kiosk host and sends the same worker to the Docker host over `ssh … bash -s`, and to the optional host when Live found it reachable. Each worker lists running containers once (`docker ps`), then follows each one with `docker logs -f --tail 10` and prefixes lines with a colored `[host/container]` tag. Streams are interleaved without a global order; containers started later are not picked up until the view is rebuilt.[^s1][^s2]

`live-logs.sh` drops successful probes only: GET or HEAD on `/health`, `/healthz`, `/ready`, `/readyz`, `/live`, `/livez` or `/metrics` with a 2xx status. Failed probes stay visible. It is a text filter on common access-log formats, not a semantic classifier.[^s3][^s5]

# Centralized log files (Logs)

`central-logs.py` reads regular `*.log` files below project folders of `KIOSK_LOG_ROOT`, ignoring dot-files and files at the root. A worker thread rescans every second (`KIOSK_LOG_POLL_SECONDS`), so new projects appear while the view is open. It keeps a cursor per file and starts with the last 20 lines. It reopens a file when its inode changes (rotation by rename) and restarts at 0 when the file shrinks (truncation). Lines are tagged with their relative path.[^s4][^s5]

The display thread never waits on the share. A scan that does not answer within 5 s shows "Partage de logs indisponible (…, lecture sans réponse)"; this matters for a hard NFS mount. With `KIOSK_LOG_REQUIRE_MOUNT=1`, the reader also reports the share as unavailable unless `KIOSK_LOG_ROOT` or its parent is a mount point. This avoids showing an empty local directory as "no logs".[^s4][^s6]

[^s1]: Workers per host and colors.
[^s2]: Container enumeration and prefixing.
[^s3]: Probe filter.
[^s4]: Discovery, cursors, rotation, stall and mount check.
[^s5]: LogsTest: discovery, rotation, truncation, blocked scan, filter.
[^s6]: Mount requirement test.
