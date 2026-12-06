# Wiki log

## 2026-12-06

- **Update** [Capture screenshots](/procedures/capture-screenshots.md): SVG rasterized to PNG by `scripts/rasterize.py`, README shows each portrait view full width.

## 2026-12-05

- **Update** [Capture screenshots](/procedures/capture-screenshots.md): Live, Resources and Logs captured from a running kiosk, anonymized by a same-length replacement table.
- **Creation** [Health input contract](/concepts/health-input-contract.md).
- **Update** [Capture screenshots](/procedures/capture-screenshots.md): script moved to `scripts/capture.py`, captures renamed `{view}-dark.svg`.
- **Update** [Terminal renderer](/components/terminal-renderer.md): screen capture with `kiosk-screenshot.sh`.

## 2026-12-04

- **Creation** [Session and view switching](/components/session-and-switching.md), [Views](/components/views.md), [Health view](/components/health-view.md), [Log readers](/components/log-readers.md), [Control API](/components/control-api.md), [Terminal renderer](/components/terminal-renderer.md).
- **Creation** [Configure local settings](/procedures/configure-local-settings.md), [Run the tests](/procedures/run-the-tests.md), [Capture screenshots](/procedures/capture-screenshots.md), [Deploy to the kiosk host](/procedures/deploy-to-the-kiosk-host.md).
- Seeded from the project's internal notes and checked against the code; hosts renamed to roles.
