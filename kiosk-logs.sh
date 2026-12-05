#!/bin/bash
set -e

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
SESSION=${KIOSK_SESSION:-kiosk}
WINDOW=${KIOSK_WINDOW:?KIOSK_WINDOW is required}

tmux new-window -d -t "$SESSION:" -n "$WINDOW" "'$SCRIPT_DIR/central-logs.sh'"
tmux set-window-option -t "$SESSION:$WINDOW" remain-on-exit on
