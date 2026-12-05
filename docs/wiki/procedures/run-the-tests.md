---
type: procedure
title: Run the tests
description: Fast mocked TDD suite, frozen quality references and on-demand latency comparison.
tags: [tests, tdd, tnr, tmux]
sources:
  - id: s1
    resource: Makefile
  - id: s2
    resource: tests/kiosk_harness.py
  - id: s3
    resource: tests/tnr/test_quality.py
  - id: s4
    resource: tests/latency.py
  - id: s5
    resource: data/tnr/prepare.py
generated:
  by: kiosk maintainers
  at: 2026-12-04T21:25:00+01:00
status: draft
---

# Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-health.txt
```

Also required: `tmux`, `flock` and the usual shell tools. No network and no `.env` are needed.[^s1][^s2]

# Commands

| Command | Scope |
| --- | --- |
| `make test PYTHON=.venv/bin/python` | `tests/tdd/`: mocked unit, contract and smoke tests under a 13 s budget |
| `make smoke PYTHON=.venv/bin/python` | only the tmux smoke tests |
| `make tnr PYTHON=.venv/bin/python` | `tests/tnr/`: frozen Health renders, HTTP answers and Live filter outputs in `data/tnr/` |
| `TNR_LATENCE=1 make tnr …` | also compares switch and render latency against a baseline tree |

The smoke bench starts a private tmux server on its own socket, with an empty config and a temporary HOME, and attaches a client on a pseudo-terminal. It copies the runtime scripts and replaces `ssh`, `docker`, `ctop` and `btop` with doubles, so real scripts run without any host.[^s2]

# Frozen references

`make tnr` compares fingerprints of 21 sampled scenarios with `data/tnr/reference.json`. Never regenerate the references to make a change pass: a divergence is a question to answer first. `make tnr-freeze` exists for an intended, reviewed change of behavior.[^s3][^s5]

# Latency

`make latency-baseline` calibrates the machine against a frozen copy of the runtime, verified by `data/tnr/source.sha256`. `TNR_LATENCE=1 make tnr` alternates the frozen and current trees over 12 pairs. Each path has a tolerance derived from the measured noise, and the alternated verdict decides.[^s4]

[^s1]: Targets and PYTHON variable.
[^s2]: KioskBench and doubles.
[^s3]: Quality check against frozen fingerprints.
[^s4]: Calibration and alternated comparison.
[^s5]: Freeze command.
