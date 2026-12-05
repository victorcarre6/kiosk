#!/bin/bash
set -e

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
successful_probe_pattern='"(GET|HEAD) /(health|healthz|ready|readyz|live|livez|metrics)([? ]|$)[^"]*"[[:space:]]+2[0-9][0-9]([[:space:]]|$)'

"$SCRIPT_DIR/all-logs.sh" "${1:-}" | grep --line-buffered -Eiv "$successful_probe_pattern"
