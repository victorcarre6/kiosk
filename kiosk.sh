#!/bin/bash
set -e

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
MODE=${1:-live}
SESSION="kiosk"

# persistent session
if ! tmux has-session -t "$SESSION" 2>/dev/null; then
    cols=$(tput cols 2>/dev/null || echo 80)
    lines=$(tput lines 2>/dev/null || echo 50)
    tmux new-session -d -s "$SESSION" -n bootstrap -x "$cols" -y "$lines"
fi

# initial view, then attach to the tty
"$SCRIPT_DIR/kioskctl" switch "$MODE"
tmux set-option -t "$SESSION" status off
# Foot accepts RGB even when terminfo does not advertise it to tmux.
if [ "${TERM:-}" = foot ]; then
    exec tmux -T RGB attach-session -t "$SESSION"
fi
exec tmux attach-session -t "$SESSION"
