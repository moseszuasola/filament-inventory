#!/bin/bash
# =============================================================================
# Stop the Filament Inventory background services
# =============================================================================

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
PID_DIR="$PROJECT_DIR/.pids"

cd "$PROJECT_DIR"

echo "[$(date)] Stopping Filament Inventory…"

stop_pid() {
    local file=$1
    local label=$2
    if [ -f "$file" ]; then
        PID=$(cat "$file")
        if kill -0 "$PID" 2>/dev/null; then
            kill "$PID" 2>/dev/null && echo "[$(date)] $label stopped (PID $PID)" || echo "[$(date)] $label already stopped"
        fi
        rm -f "$file"
    fi
}

stop_pid "$PID_DIR/flask.pid" "Flask"
stop_pid "$PID_DIR/tunnel.pid" "Tunnel"

echo "[$(date)] Done."
