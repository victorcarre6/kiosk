#!/bin/bash
set -e

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
WORKER="$SCRIPT_DIR/log-worker.sh"
include_optional=${1:-}

# hosts from the local configuration
. "$SCRIPT_DIR/kiosk-env.sh"
: "${KIOSK_HOST:?copy .env.example to .env}"
: "${KIOSK_DOCKER_HOST:?copy .env.example to .env}"
: "${KIOSK_OPTIONAL_HOST:?copy .env.example to .env}"

# kiosk host and Docker host
"$WORKER" "$KIOSK_HOST" 32 &
ssh -o BatchMode=yes -o ConnectTimeout=3 "$KIOSK_DOCKER_HOST" \
    bash -s -- "$KIOSK_DOCKER_HOST" 33 < "$WORKER" &

# optional host when available for the view
if [ "$include_optional" = "$KIOSK_OPTIONAL_HOST" ]; then
    ssh -o BatchMode=yes -o ConnectTimeout=3 "$KIOSK_OPTIONAL_HOST" \
        bash -s -- "$KIOSK_OPTIONAL_HOST" 36 < "$WORKER" &
fi

wait
