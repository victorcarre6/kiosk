#!/bin/bash
set -euo pipefail

session=${KIOSK_SESSION:-kiosk}
output=${KIOSK_OUTPUT:-VGA-1}

if ! command -v grim >/dev/null; then
    printf '%s\n' 'Capture Kiosk : grim est requis.' >&2
    exit 1
fi

# pick the Foot process that holds the session tmux client
mapfile -t clients < <(
    tmux list-clients -t "$session" -F '#{client_pid} #{client_termname}' 2>/dev/null |
        awk '$2 == "foot" { print $1 }'
)
if [ "${#clients[@]}" -ne 1 ]; then
    printf 'Capture Kiosk : un seul client Foot doit être attaché à %s.\n' "$session" >&2
    exit 1
fi

pid=${clients[0]}
while [ "$pid" -gt 1 ]; do
    proc=$(ps -p "$pid" -o ppid=,comm=) || break
    read -r parent process <<< "$proc"
    if [ "$process" = foot ]; then
        break
    fi
    pid=$parent
done
if [ "${process:-}" != foot ] || [ ! -r "/proc/$pid/environ" ]; then
    printf '%s\n' 'Capture Kiosk : processus Foot introuvable.' >&2
    exit 1
fi

# get the Wayland socket of the attached terminal
runtime=
display=
while IFS= read -r -d '' variable; do
    case "$variable" in
        XDG_RUNTIME_DIR=*) runtime=${variable#*=} ;;
        WAYLAND_DISPLAY=*) display=${variable#*=} ;;
    esac
done < "/proc/$pid/environ"

socket=$display
if [[ $display != /* ]]; then
    socket="$runtime/$display"
fi
if [ -z "$display" ] || [ ! -S "$socket" ]; then
    printf '%s\n' 'Capture Kiosk : socket Wayland de Foot introuvable.' >&2
    exit 1
fi

exec timeout 10s env -u WAYLAND_SOCKET XDG_RUNTIME_DIR="$runtime" WAYLAND_DISPLAY="$display" grim -o "$output" -
