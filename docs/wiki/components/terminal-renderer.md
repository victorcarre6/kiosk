---
type: component
title: Terminal renderer
description: Linux console or Cage and Foot under Wayland, with font size per view, rollback and screen capture.
tags: [wayland, cage, foot, btop, rollback]
sources:
  - id: s1
    resource: kiosk-terminal.sh
  - id: s2
    resource: kiosk-wayland.sh
  - id: s3
    resource: kiosk-terminal-mode
  - id: s4
    resource: kiosk-font-size
  - id: s5
    resource: setup-kiosk-terminal.sh
  - id: s6
    resource: foot.ini
  - id: s7
    resource: tests/tdd/test_kiosk_smoke.py
  - id: s8
    resource: kiosk-screenshot.sh
generated:
  by: kiosk maintainers
  at: 2026-12-05T10:00:00+01:00
status: draft
---

# Mode selection

`kiosk-terminal.sh` reads `~/.config/kiosk/terminal-mode` (default `legacy`). Legacy runs `kiosk.sh` on the Linux console. Wayland needs `cage`, `foot` and `wlr-randr`. If one is missing, or if Cage exits with an error, the script switches back to legacy and starts the console path.[^s1][^s7]

Under Cage, `kiosk-wayland.sh` rotates the output by 270° for a portrait screen (output name `VGA-1` in the script), then starts Foot fullscreen with `foot.ini`: FreeMono 10 px, no padding, black background. The reason for Wayland is glyph coverage. The Linux console font lacked Braille (U+2800–U+28FF), which btop uses for dense graphs.[^s2][^s6]

# Reversible switch

`kiosk-terminal-mode wayland` backs up `btop_small.conf` once, locally and on the remote hosts. It sets `graph_symbol = "braille"`, then records the mode. `legacy` restores the backups and tolerates unreachable hosts. This is not a distributed transaction: a failed activation can leave some hosts changed.[^s3]

# Font size per view

Before each switch, `kiosk-font-size` sends Foot zoom shortcuts through `wtype`: compact (10 px base) for Resources, one step larger for the other views. It then waits 0.5 s so tmux sees the new size before building panes. It does nothing when no Foot client is attached. With the reference screen, readable gives 128×113 cells.[^s4]

# Install and restore

`setup-kiosk-terminal.sh install` installs the Wayland packages with apt and backs up `.bashrc`. It replaces the expected legacy launch line with the wrapper, keeps the getty, and leaves the mode on legacy. `restore` puts the `.bashrc` backup back.[^s5]

# Screen capture

`kiosk-screenshot.sh` writes a PNG of the physical screen to stdout, for example `ssh -T <kiosk host> '~/scripts/kiosk/kiosk-screenshot.sh' > kiosk.png`. It needs `grim` and exactly one Foot client attached to the session. It walks up from that tmux client to the Foot process, reads `XDG_RUNTIME_DIR` and `WAYLAND_DISPLAY` from its environment, then captures output `KIOSK_OUTPUT` (default `VGA-1`) with a 10 s timeout. The image follows the compositor rotation, and it is the only check of the final colors: what tmux sends is not what Foot renders without the `RGB` client feature.[^s8]

[^s1]: Mode file and fallbacks.
[^s2]: Rotation and Foot launch.
[^s3]: btop backups and graph symbols.
[^s4]: Foot detection and zoom steps.
[^s5]: install_terminal and restore_terminal.
[^s6]: Foot settings.
[^s7]: Wayland start and legacy fallback test.
[^s8]: Foot client lookup, Wayland socket and grim capture.
