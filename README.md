# Kiosk

A **tmux monitoring kiosk** for a wall screen: one persistent session, four exclusive views (containers, machine resources, centralized logs, service health) and two ways to switch them, the `kioskctl` CLI and an authenticated HTTP API for a dashboard.
Built from plain shell scripts, `tmux`, `ctop`, `btop` and a **Textual** health dashboard.

Hosts, addresses and paths live in a git-ignored `.env`; the tests and the Health screenshot use synthetic data, and the other screenshots are real captures anonymized with a local replacement table. On-screen labels are in French.

![Health view](docs/screenshots/health-dark.png)

---

## Infrastructure

- **To run it**: a Linux machine with a screen (TTY1, or Cage + Foot under Wayland), `tmux`, `flock`, `ctop` and `btop`. Remote hosts are reached by non-interactive SSH (key auth, aliases from `~/.ssh/config` work).
- **For the Health view**: Python 3 with `textual` (`requirements-health.txt`), and a status API with the [Health input contract](docs/wiki/concepts/health-input-contract.md), such as Omphalos.
- **For the Logs view**: a directory of project `*.log` files, usually a mounted share (`KIOSK_LOG_ROOT`).
- **To test it and capture screenshots**: Python 3, `tmux`, GNU `make` and `timeout` (coreutils). No network and no `.env` needed.
- **To rasterize the screenshots** (optional): Playwright with its Chromium, in a dedicated Python virtualenv (`PLAYWRIGHT_PYTHON`).

```bash
cp .env.example .env              # set the hosts by role, the status API URL and the log root
./kiosk.sh                        # start the session on the current terminal (view: live)
./kioskctl switch health          # switch views: live, resources, logs, health
./kioskctl status
```

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-health.txt
make test PYTHON=.venv/bin/python
```

The control API is a systemd user service (`kiosk-control.service`) that reads its token from `~/.config/kiosk/control.env` and listens on port **8765**: `GET /status`, `POST /view` with `{"view": "health"}`, bearer token required.

---

## Logic

**Session and switching**

- `kiosk.sh`: creates the persistent `kiosk` tmux session without status bar, builds the first view and attaches the terminal.
- `kioskctl`: `switch <view>` builds the new view off-screen with `kiosk-<view>.sh`, moves the attached clients to it, then kills the old window, under a `flock`; a failing builder leaves the previous view on screen. `status` prints the current view.
- `kiosk-env.sh`: loads `.env` for every script.

**Views**

- `kiosk-live.sh`: local and remote `ctop`, Docker logs without successful health probes (`live-logs.sh` filters `all-logs.sh`, one `log-worker.sh` stream per container), plus `btop` of an optional host when it answers.
- `kiosk-resources.sh`: four `btop` in a 2×2 grid.
- `kiosk-logs.sh` → `central-logs.py`: follows every project log, including new files and rotations, and reports an unavailable or empty share.
- `kiosk-health.sh` → `kiosk-status.py`: Textual dashboard of service checks, machine sources, latencies and Argos collection activity, at 128×113 or 80×24 cells.

**Control and display**

- `kiosk-control.py`: HTTP relay to `kioskctl` with a bearer token, strict request validation and no shell.
- `kiosk-terminal.sh`, `kiosk-wayland.sh`, `kiosk-terminal-mode`, `kiosk-font-size`: Linux console or Cage + Foot with portrait rotation, Braille glyphs for `btop`, font size per view and rollback to the console.

Details per component: [docs/wiki/components/](docs/wiki/components/index.md).

---

## Diagrams

**Network**: who talks to whom.

```mermaid
flowchart LR
  dashboard["Dashboard<br/>(any HTTP client)"] -- "HTTP :8765, bearer token" --> api["kiosk-control.py<br/>(systemd user service)"]
  api --> ctl["kioskctl"]
  ctl --> tmux["tmux session kiosk"]
  tmux --> screen["Screen<br/>(TTY or Cage + Foot)"]
  tmux -- "SSH: ctop, btop, docker logs" --> remote["Docker host, optional host,<br/>macOS host"]
  tmux -- "HTTP: /api/status, /api/argos/status" --> status["Status API<br/>(Omphalos)"]
  tmux -- "file reads" --> share[("Log share<br/>KIOSK_LOG_ROOT")]
```

**Flow**: from a switch request to the screen.

```mermaid
flowchart LR
  request["kioskctl switch view<br/>or POST /view"] --> lock["flock"]
  lock --> font["kiosk-font-size"]
  font --> builder["kiosk-view.sh<br/>builds a detached window"]
  builder -- "failure" --> keep["previous view kept"]
  builder -- "success" --> move["attached clients moved"]
  move --> cleanup["old window killed,<br/>KIOSK_VIEW published"]
```

**Tree**: the repository.

```mermaid
flowchart TD
  root["kiosk/"] --> runtime["*.sh, kioskctl, *.py<br/>runtime scripts"]
  root --> conf[".env.example, foot.ini,<br/>btop_small.conf, kiosk-control.service"]
  root --> tests["tests/"]
  root --> data["data/tnr/<br/>synthetic scenarios + frozen refs"]
  root --> scripts["scripts/<br/>capture"]
  root --> docs["docs/"]
  tests --> tdd["tdd/<br/>unit, HTTP and tmux smoke tests"]
  tests --> tnr["tnr/<br/>quality and latency non-regression"]
  docs --> wiki["wiki/<br/>canonical project wiki"]
  docs --> shots["screenshots/"]
```

---

## Tests

```bash
make test PYTHON=.venv/bin/python          # tests/tdd/: config, control API, views, tmux smoke tests, under 13 s
make tnr PYTHON=.venv/bin/python           # tests/tnr/: 21 synthetic scenarios vs frozen render, HTTP and log fingerprints
make screenshots PYTHON=.venv/bin/python PLAYWRIGHT_PYTHON=<playwright python>   # Health captures on synthetic data, SVG then PNG
```

- Smoke tests run a private tmux server with doubles for `ssh`, `ctop`, `btop` and `docker`, a PTY client and a temporary `HOME`; Health tests use synthetic API responses and a frozen clock.
- All test data is synthetic: `data/tnr/scenarios.py` builds the scenarios, `data/tnr/` holds the sample and its frozen references.
- `make tnr-freeze` regenerates the references from a frozen copy of the starting runtime, only after an intended and reviewed change of output.
- An optional latency check alternates the frozen and current runtimes (`make latency-baseline`, then `TNR_LATENCE=1 make tnr`).

Details: [docs/wiki/procedures/run-the-tests.md](docs/wiki/procedures/run-the-tests.md).

---

## Screenshots

Rendered by `scripts/capture.py`: Textual SVG export of Health on synthetic data (`make screenshots`); Live, Resources and Logs captured on a running kiosk with `tmux capture-pane`, anonymized by a git-ignored `capture.local.toml`, then exported by Rich (`make screenshots-host`). `scripts/rasterize.py` then renders each SVG to PNG in Chromium, offline ([procedure](docs/wiki/procedures/capture-screenshots.md)). The screen is portrait, so each view takes the full width.

**Live**

![Live](docs/screenshots/live-dark.png)

**Resources**

![Resources](docs/screenshots/resources-dark.png)

**Logs**

![Logs](docs/screenshots/logs-dark.png)

**Health**

![Health](docs/screenshots/health-dark.png)

Compact layout (80×24): [health](docs/screenshots/health-compact-dark.png).

---

## Adapting it

- **Your machines**: set the four host roles in `.env` (`KIOSK_HOST`, `KIOSK_DOCKER_HOST`, `KIOSK_OPTIONAL_HOST`, `KIOSK_MAC_HOST`); pane layouts are in `kiosk-live.sh` and `kiosk-resources.sh`.
- **Another status API**: set `KIOSK_OMPHALOS_URL`, or adapt the fetch and the target join in `kiosk-status.py` to your JSON, following the [Health input contract](docs/wiki/concepts/health-input-contract.md).
- **Your logs**: `KIOSK_LOG_ROOT` and `KIOSK_LOG_REQUIRE_MOUNT`; the Live probe filter is in `live-logs.sh`.
- **Screen and display**: rotation and output name in `kiosk-wayland.sh`, font in `foot.ini`, sizes per view in `kiosk-font-size`.
- **Deployment**: `rsync.sh` copies the runtime to `KIOSK_HOST` without `--delete`; see [Deploy to the kiosk host](docs/wiki/procedures/deploy-to-the-kiosk-host.md).
- **Every change**: start with a test in `tests/tdd/`, run `make test` and `make tnr`, rerun `make screenshots` (and `make screenshots-host`) after a visible change, then check each switched view on the screen.

Project knowledge for humans and coding agents: [docs/wiki/index.md](docs/wiki/index.md) and [AGENTS.md](AGENTS.md).

---

## Prompt after cloning

Run a coding agent at the repository root with:

```text
Read AGENTS.md and docs/wiki/index.md. Create .venv from requirements-health.txt, run make test and make tnr, and report the results. Then explain which files and .env settings I must change to run Kiosk on my own machines, without editing anything yet.
```

---

## License

MIT — see [LICENSE](LICENSE).
