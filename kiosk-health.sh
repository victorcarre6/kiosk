#!/bin/bash
set -e

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
SESSION=${KIOSK_SESSION:-kiosk}
WINDOW=${KIOSK_WINDOW:?KIOSK_WINDOW is required}

# the same interpreter checks the dependency and starts the pane
python="$HOME/.local/share/kiosk/health-venv/bin/python"
if [ ! -x "$python" ]; then
    python=$(command -v python3)
fi
if ! "$python" -c 'from textual.app import App; from textual.widgets import Static'; then
    printf '%s\n' 'Santé : Textual indisponible. Installer requirements-health.txt.' >&2
    exit 1
fi

# load the entry point without starting Textual or querying the sources
if ! "$python" -c 'import runpy, sys; runpy.run_path(sys.argv[1])' "$SCRIPT_DIR/kiosk-status.py"; then
    printf '%s\n' 'Santé : chargement du point d’entrée impossible.' >&2
    exit 1
fi

# the pane gets the Omphalos URL from the local configuration
. "$SCRIPT_DIR/kiosk-env.sh"
tmux new-window -d -t "$SESSION:" -n "$WINDOW" \
    -e "KIOSK_OMPHALOS_URL=${KIOSK_OMPHALOS_URL:?copy .env.example to .env}" \
    "$python" "$SCRIPT_DIR/kiosk-status.py"
tmux set-window-option -t "$SESSION:$WINDOW" remain-on-exit on
