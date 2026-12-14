#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

DOCKER_BIN="$(command -v docker || true)"
if [[ -z "$DOCKER_BIN" && -x "/Applications/Docker.app/Contents/Resources/bin/docker" ]]; then
  DOCKER_BIN="/Applications/Docker.app/Contents/Resources/bin/docker"
fi
if [[ -z "$DOCKER_BIN" ]]; then
  echo "Error: Docker CLI not found. Install Docker Desktop or add docker to PATH." >&2
  exit 1
fi

if ! "$DOCKER_BIN" compose ps --status running --services 2>/dev/null | grep -qx "app"; then
  "$DOCKER_BIN" compose up -d >/dev/null
fi

EXEC_ARGS=(compose exec)
if [[ ! -t 0 || ! -t 1 ]]; then
  EXEC_ARGS+=(-T)
fi
EXEC_ARGS+=(app /opt/venv/bin/python -m autonomous_rc_car)

exec "$DOCKER_BIN" "${EXEC_ARGS[@]}" ${@+"$@"}
