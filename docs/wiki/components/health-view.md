---
type: component
title: Health view
description: Textual dashboard that reads the Omphalos status API and Argos activity.
tags: [textual, health, omphalos, argos]
sources:
  - id: s1
    resource: kiosk-status.py
  - id: s2
    resource: tests/tdd/test_kiosk_views.py
  - id: s3
    resource: data/tnr/scenarios.py
  - id: s4
    resource: requirements-health.txt
generated:
  by: kiosk maintainers
  at: 2026-12-04T21:20:00+01:00
status: draft
---

# Inputs

`kiosk-status.py` polls two routes of the Omphalos API given by `KIOSK_OMPHALOS_URL`: `/api/status` (services, checks, machines, `generated_at`, `checked_at`) and `/api/argos/status` (progress and history for the `ia` and `cyber` collection modes). It runs one poll at a time, every 5 s, with both requests in a two-thread pool, so a slow source never blocks the display. The only dependency is `textual`, pinned in `requirements-health.txt`. Omphalos and Argos are sibling projects; any API with the same JSON shape works.[^s1][^s4]

# What it shows

- A header with the issue count, API availability and snapshot age.
- The highest-priority issue: target, reason, check age and observed duration when known.
- Availability history of healthy services and online machine sources, one sample per new snapshot generation; a source loss leaves a gap, distinct from a measured 0 %.
- Per-target inventories with state, check age, latency and the last 12 (or 8 at narrow width) generations.
- Machine measurements (CPU, load, RAM, swap, temperatures, busiest disk), with the NAS mount source always listed last.
- Argos IA and Cyber cards with their last known success and recent runs. A run is flagged as stalled after 120 s without progress between fresh generations.
- Other issues with an overflow counter, locally observed changes, and latency tables and curves that use the remaining rows.[^s1][^s2]

# Time semantics

`checked_at` dates a probe, `generated_at` dates the aggregated snapshot. After an API loss the view keeps the last snapshot, marks it as retained and resets local observations. It resumes only when a new generation arrives, so a replayed snapshot never fakes recovery.[^s1][^s2]

# Sizes

The reference layout is 128×113 (portrait 24″ screen under Foot). A compact layout keeps the operational sections at 80×24. Tests render both sizes from synthetic responses, and `make tnr` freezes their text and styles.[^s2][^s3]

[^s1]: Monitor, poll, issues and dashboard layout.
[^s2]: HealthTest scenarios: caches, outages, overflow, latency, sizes.
[^s3]: Synthetic Omphalos and Argos responses.
[^s4]: Pinned Textual version.
