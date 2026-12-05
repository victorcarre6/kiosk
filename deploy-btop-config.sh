#!/bin/bash
set -e

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
SOURCE="$SCRIPT_DIR/btop_small.conf"
REMOTE_CONFIG=".config/btop/btop_small.conf"

# hosts from the local configuration
. "$SCRIPT_DIR/kiosk-env.sh"
: "${KIOSK_DOCKER_HOST:?copy .env.example to .env}"
: "${KIOSK_OPTIONAL_HOST:?copy .env.example to .env}"
: "${KIOSK_MAC_HOST:?copy .env.example to .env}"

# kiosk host
mkdir -p "$HOME/.config/btop"
install -m 644 "$SOURCE" "$HOME/$REMOTE_CONFIG"

# linux machines
for host in "$KIOSK_DOCKER_HOST" "$KIOSK_OPTIONAL_HOST"; do
    ssh "$host" 'mkdir -p "$HOME/.config/btop"'
    scp -q "$SOURCE" "$host:$REMOTE_CONFIG"
done

# macOS host and homebrew path
ssh "$KIOSK_MAC_HOST" 'mkdir -p "$HOME/.config/btop"'
scp -q "$SOURCE" "$KIOSK_MAC_HOST:$REMOTE_CONFIG"
ssh "$KIOSK_MAC_HOST" \
    'sed -i "" "s|/usr/share/btop/themes|/opt/homebrew/share/btop/themes|" "$HOME/.config/btop/btop_small.conf"'
