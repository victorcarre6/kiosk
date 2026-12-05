#!/bin/bash
set -e

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
SESSION=${KIOSK_SESSION:-kiosk}
WINDOW=${KIOSK_WINDOW:?KIOSK_WINDOW is required}

# hosts from the local configuration
. "$SCRIPT_DIR/kiosk-env.sh"
: "${KIOSK_DOCKER_HOST:?copy .env.example to .env}"
: "${KIOSK_OPTIONAL_HOST:?copy .env.example to .env}"

# optional host availability at launch
logs_command="$SCRIPT_DIR/live-logs.sh"
optional_available=false
if ssh -o BatchMode=yes -o ConnectTimeout=2 "$KIOSK_OPTIONAL_HOST" true 2>/dev/null; then
    optional_available=true
    logs_command="$logs_command $KIOSK_OPTIONAL_HOST"
fi

# commands started by tmux without an interactive shell
tmux new-window -d -t "$SESSION:" -n "$WINDOW" 'ctop'
tmux set-window-option -t "$SESSION:$WINDOW" remain-on-exit on
tmux split-window -v -t "$SESSION:$WINDOW.0" \
    "ssh -o BatchMode=yes -o ConnectTimeout=3 -t $KIOSK_DOCKER_HOST ctop"
tmux resize-pane -t "$SESSION:$WINDOW.0" -y 10
tmux split-window -v -t "$SESSION:$WINDOW.1" "$logs_command"
tmux resize-pane -t "$SESSION:$WINDOW.1" -y 16

# btop and log height when the optional host answers
if "$optional_available"; then
    tmux split-window -v -t "$SESSION:$WINDOW.2" \
        "ssh -o BatchMode=yes -o ConnectTimeout=3 -t $KIOSK_OPTIONAL_HOST \"btop -c ~/.config/btop/btop_small.conf --force-utf\""
    tmux resize-pane -t "$SESSION:$WINDOW.2" -y 20
fi
