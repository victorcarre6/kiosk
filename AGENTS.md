# AGENTS.md — Kiosk

Kiosk is a persistent tmux session for a monitoring screen, with four exclusive views (`live`, `resources`, `logs`, `health`), a control CLI (`kioskctl`) and an authenticated HTTP API (`kiosk-control.py`). These instructions are for an agent that adapts Kiosk to a new set of machines. `CLAUDE.md` imports this file.

**Local instructions**: if `AGENTS.local.md` exists, read it first and follow it; it describes the actual installation and wins over this file. It is git-ignored, like `.env` and every `*.local.*` file.

## Layout

- Runtime: flat shell scripts at the root, `kiosk-status.py` (Health view, Textual), `central-logs.py` (Logs view), `kiosk-control.py` and `kiosk-control.service` (API).
- Configuration: `.env`, copied from `.env.example`, holds hosts by role, the Omphalos URL and the log root. Never write a host name, IP address or private path into the code, the tests or the docs.
- Tests: `tests/tdd/` (fast, mocked), `tests/tnr/` with frozen references in `data/tnr/`, helpers in `tests/`.
- Knowledge: `docs/wiki/` (Open Knowledge Format, English), read it before a change and update it after one. Screenshots: `docs/screenshots/`.

## Commands

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-health.txt
make test PYTHON=.venv/bin/python         # needs tmux; no network, no .env
make tnr PYTHON=.venv/bin/python          # frozen quality references
make screenshots PYTHON=.venv/bin/python PLAYWRIGHT_PYTHON=<playwright python>  # Health SVG captures on synthetic data, then PNG of every SVG
make screenshots-host PYTHON=.venv/bin/python PLAYWRIGHT_PYTHON=<playwright python>  # real tmux views, anonymized by capture.local.toml
```

## Rules

- Write the test first in `tests/tdd/` for any change of behavior. Keep `make test` and `make tnr` green.
- Never run `make tnr-freeze` to make a change pass: a diverging reference is a question for the maintainer.
- Keep changes minimal and in the style of the existing scripts; no speculative options.
- Deploy with a dry run first, then `./rsync.sh`, then `kioskctl switch <view>` for each touched view on the kiosk host, and check that the panes are alive. A zero exit code is not enough. See [Deploy to the kiosk host](docs/wiki/procedures/deploy-to-the-kiosk-host.md).
- Restarting `kiosk-control.service` or changing the display stack is the maintainer's call: give the command, do not run it unasked.
- Report the checks actually run and their limits; never invent a measurement.
