#!/bin/bash
set -e

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
SESSION=${KIOSK_SESSION:-kiosk}
WINDOW=${KIOSK_WINDOW:?KIOSK_WINDOW is required}

# hosts from the local configuration
. "$SCRIPT_DIR/kiosk-env.sh"
: "${KIOSK_DOCKER_HOST:?copy .env.example to .env}"
: "${KIOSK_OPTIONAL_HOST:?copy .env.example to .env}"
: "${KIOSK_MAC_HOST:?copy .env.example to .env}"

# one btop per machine
optional_command="ssh -o BatchMode=yes -o ConnectTimeout=3 -t $KIOSK_OPTIONAL_HOST \"btop -c ~/.config/btop/btop_small.conf --force-utf\""
mac_command="ssh -o BatchMode=yes -o ConnectTimeout=3 -t $KIOSK_MAC_HOST \"btop -c ~/.config/btop/btop_small.conf --force-utf\""
local_command='~/.local/bin/btop -c ~/.config/btop/btop_small.conf --force-utf'
docker_command="ssh -o BatchMode=yes -o ConnectTimeout=3 -t $KIOSK_DOCKER_HOST \"~/.local/bin/btop -c ~/.config/btop/btop_small.conf\""

# four equal quadrants
tmux new-window -d -t "$SESSION:" -n "$WINDOW" "$optional_command"
tmux set-window-option -t "$SESSION:$WINDOW" remain-on-exit on
optional_pane=$(tmux display-message -p -t "$SESSION:$WINDOW.0" '#{pane_id}')
mac_pane=$(tmux split-window -h -p 50 -t "$optional_pane" -P -F '#{pane_id}' "$mac_command")
tmux split-window -v -p 50 -t "$optional_pane" "$local_command"
tmux split-window -v -p 50 -t "$mac_pane" "$docker_command"
