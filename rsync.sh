#!/bin/bash
set -e

# local tree and remote destination
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
. "$SCRIPT_DIR/kiosk-env.sh"
REMOTE_HOST=${KIOSK_HOST:?copy .env.example to .env}
REMOTE_DIR="scripts/kiosk"

# prepare, then sync
ssh "$REMOTE_HOST" "mkdir -p \"\$HOME/$REMOTE_DIR\""
rsync -av \
    --exclude '.git/' \
    --exclude '.agents/' \
    --exclude '.codex/' \
    --exclude '__pycache__/' \
    --exclude '*.pyc' \
    --exclude 'rsync.sh' \
    --exclude 'test_*.py' \
    --exclude '/tests/' --exclude '/data/' \
    --exclude '/lab/' --exclude '/Makefile' \
    --exclude '/.env' --exclude '*.local.*' --exclude '/.env.example' \
    --exclude '/.venv/' --exclude '/.claude/' --exclude '/.aws/' --exclude '/.gitignore' \
    --exclude '/docs/' --exclude '/README.md' --exclude '/LICENSE' --exclude '/scripts/' \
    --exclude '/AGENTS.md' --exclude '/CLAUDE.md' \
    "$SCRIPT_DIR/" \
    "$REMOTE_HOST:~/$REMOTE_DIR/"
