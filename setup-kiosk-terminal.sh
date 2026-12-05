#!/bin/bash
set -e

ACTION=${1:-install}
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
CONFIG_DIR="$HOME/.config/kiosk"
BASHRC="$HOME/.bashrc"
BASHRC_BACKUP="$CONFIG_DIR/bashrc.legacy-backup"

install_terminal() {
    if [ "$(id -u)" -eq 0 ]; then
        echo "Run this script as the kiosk user, not as root." >&2
        exit 1
    fi

    sudo apt-get update
    sudo apt-get install -y cage foot wlr-randr wtype
    foot --check-config --config="$SCRIPT_DIR/foot.ini"

    mkdir -p "$CONFIG_DIR"
    if [ ! -f "$BASHRC_BACKUP" ]; then
        cp -p "$BASHRC" "$BASHRC_BACKUP"
    fi

    kiosk_lines=$(grep -c '^[[:space:]]*~/scripts/kiosk/kiosk\.sh$' "$BASHRC" || true)
    if [ "$kiosk_lines" -ne 1 ]; then
        echo "Expected one legacy kiosk.sh launch in $BASHRC, found $kiosk_lines." >&2
        exit 1
    fi

    sed -i \
        -e '/^export TERM=xterm-256color$/d' \
        -e 's|^[[:space:]]*~/scripts/kiosk/kiosk\.sh$|        exec ~/scripts/kiosk/kiosk-terminal.sh|' \
        -e '/^[[:space:]]*exec bash$/d' \
        "$BASHRC"

    "$SCRIPT_DIR/kiosk-terminal-mode" legacy
}

restore_terminal() {
    "$SCRIPT_DIR/kiosk-terminal-mode" legacy

    if [ ! -f "$BASHRC_BACKUP" ]; then
        echo "Missing backup: $BASHRC_BACKUP" >&2
        exit 1
    fi

    cp -p "$BASHRC_BACKUP" "$BASHRC"
}

case "$ACTION" in
    install)
        install_terminal
        ;;
    restore)
        restore_terminal
        ;;
    *)
        echo "Usage: $0 install | restore" >&2
        exit 1
        ;;
esac
