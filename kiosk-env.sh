# Local settings of this install, copied from .env.example (sourced by the scripts).
KIOSK_ENV_FILE=${KIOSK_ENV_FILE:-$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/.env}
if [ -f "$KIOSK_ENV_FILE" ]; then
    set -a
    . "$KIOSK_ENV_FILE"
    set +a
fi
