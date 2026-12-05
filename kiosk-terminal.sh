#!/bin/bash
set -e

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
MODE_FILE="$HOME/.config/kiosk/terminal-mode"
MODE="legacy"

if [ -f "$MODE_FILE" ]; then
    MODE=$(<"$MODE_FILE")
fi

# fallback Linux console
if [ "$MODE" != "wayland" ]; then
    exec "$SCRIPT_DIR/kiosk.sh"
fi

# missing dependencies: immediate return to the TTY
if ! command -v cage >/dev/null || \
    ! command -v foot >/dev/null || \
    ! command -v wlr-randr >/dev/null; then
    "$SCRIPT_DIR/kiosk-terminal-mode" legacy || true
    exec "$SCRIPT_DIR/kiosk.sh"
fi

# Wayland session; any error restores the legacy path
if cage -- "$SCRIPT_DIR/kiosk-wayland.sh"; then
    exit 0
fi

"$SCRIPT_DIR/kiosk-terminal-mode" legacy || true
exec "$SCRIPT_DIR/kiosk.sh"
