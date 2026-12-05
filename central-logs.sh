#!/bin/bash
set -e

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
. "$SCRIPT_DIR/kiosk-env.sh"
exec python3 "$SCRIPT_DIR/central-logs.py"
