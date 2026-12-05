#!/bin/bash
set -e

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
OUTPUT="VGA-1"

# portrait screen rotation
wlr-randr --output "$OUTPUT" --transform 270

# full-screen terminal
exec foot --config="$SCRIPT_DIR/foot.ini" "$SCRIPT_DIR/kiosk.sh"
