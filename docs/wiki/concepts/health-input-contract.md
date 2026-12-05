---
type: concept
title: Health input contract
description: JSON shape the Health view reads from the Omphalos status API and its Argos activity route.
tags: [omphalos, argos, api, json, contract]
sources:
  - id: s1
    resource: kiosk-status.py
  - id: s2
    resource: data/tnr/scenarios.py
  - id: s3
    resource: .env.example
generated:
  by: kiosk maintainers
  at: 2026-12-05T14:53:23+01:00
status: draft
---

# Routes

The Health view polls two routes under `KIOSK_OMPHALOS_URL`: `/api/status` and `/api/argos/status`. Any service that serves the same JSON shape can replace Omphalos.[^s1][^s3]

# `/api/status`

A response counts as a snapshot only when `services`, `checks` and `machines` are all lists. Otherwise the view keeps the last snapshot and marks the source as unavailable.[^s1]

| Field | Shape | Use |
| --- | --- | --- |
| `services` | `[{id, name}]` | Catalog of service targets; a service without a check is shown as not probed. |
| `checks` | `[{id, status, status_code, latency_ms, checked_at}]` | Joined to `services` by `id`; `status` is `healthy`, `degraded` or `down`; `status_code` gives the `HTTP <code>` reason. |
| `machines` | `[{id, name, status, error, checked_at, latency_ms, metrics}]` | Machine sources; `status` is `online` or `offline`; the machine with id `nas` is always listed last. |
| `metrics` | `cpu {load_1m, logical_cores, temperature_c}`, `memory {total_bytes, …}`, `gpus [{utilization_percent}]`, `filesystems [{mountpoint, …}]` | Optional machine measurements; a missing value is shown as `—`. |
| `generated_at`, `checked_at`, `freshness` | Unix time, Unix time, string | `generated_at` identifies a snapshot generation: a repeated generation adds no sample. |

# `/api/argos/status`

One object per collection mode, `ia` and `cyber`. Each mode holds a `progress` cache and a `history` cache; each cache carries `freshness`, `generated_at`, `checked_at` and `data`.[^s1][^s2]

- `progress.data`: `running` (boolean, required), `started_at`, `finished_at`, `error`, `result.errors`, and `progress {stage, label, percent, completed, total, failed}`.
- `history.data`: `runs` (list, required), each with `status`, `started_at`, `finished_at` and `result {new, failed_sources}`. The last success is the latest `completed` run with a `finished_at`.

# Example

`data/tnr/scenarios.py` builds synthetic responses for the nominal, incident, burst and recovery profiles. It is the smallest working example of both routes.[^s2]

[^s1]: Fetch, snapshot validation, target join, machine metrics and Argos modes.
[^s2]: Synthetic Omphalos and Argos responses used by the tests and the screenshots.
[^s3]: Base URL setting.
