#!/bin/bash
# =============================================================================
# Filament Inventory Launcher
# Starts the Flask app and optionally a public tunnel (cloudflared or ngrok).
# =============================================================================

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
LOGS_DIR="$PROJECT_DIR/logs"
PID_DIR="$PROJECT_DIR/.pids"

cd "$PROJECT_DIR"

mkdir -p "$LOGS_DIR" "$PID_DIR"

# ---------------------------------------------------------------------------
# Load tunnel preference from settings.json (if exists)
# ---------------------------------------------------------------------------
TUNNEL_CMD=""
TUNNEL_NAME=""
if [ -f "$PROJECT_DIR/settings.json" ]; then
    TUNNEL_TYPE=$(python3 -c "
import json, sys
try:
    d=json.load(open('$PROJECT_DIR/settings.json'))
    print(d.get('tunnel_type','').lower().strip())
except: print('')
" 2>/dev/null || true)
    if [ "$TUNNEL_TYPE" = "cloudflared" ] && command -v cloudflared &> /dev/null; then
        TUNNEL_NAME=$(python3 -c "
import json
d=json.load(open('$PROJECT_DIR/settings.json'))
print(d.get('tunnel_name','filament'))
" 2>/dev/null || echo "filament")
        TUNNEL_TOKEN=$(python3 -c "
import json, sys
d=json.load(open('$PROJECT_DIR/settings.json'))
token = d.get('tunnel_token','')
print(token)
" 2>/dev/null || echo "")
        if [ -n "$TUNNEL_TOKEN" ]; then
            TUNNEL_CMD="cloudflared tunnel run --token $TUNNEL_TOKEN $TUNNEL_NAME"
        else
            TUNNEL_CMD="cloudflared tunnel run $TUNNEL_NAME"
        fi
    elif [ "$TUNNEL_TYPE" = "ngrok" ] && command -v ngrok &> /dev/null; then
        PORT=$(python3 -c "
import json
d=json.load(open('$PROJECT_DIR/settings.json'))
print(d.get('tunnel_port','5001'))
" 2>/dev/null || echo "5001")
        TUNNEL_CMD="ngrok http $PORT"
    fi
fi

# ---------------------------------------------------------------------------
# Start Flask
# ---------------------------------------------------------------------------
echo "[$(date)] Starting Filament Inventory…"

# Check Python
if ! command -v python3 &> /dev/null; then
    echo "ERROR: Python 3 not found."
    exit 1
fi

# Check dependencies
if [ -d "$PROJECT_DIR/.venv" ]; then
    PYTHON="$PROJECT_DIR/.venv/bin/python3"
    PIP="$PROJECT_DIR/.venv/bin/pip3"
else
    PYTHON="python3"
    PIP="pip3"
fi

$PYTHON -c "import flask" 2>/dev/null || {
    echo "Installing Python dependencies…"
    $PIP install -r "$PROJECT_DIR/requirements.txt"
}

# Start Flask in background
nohup $PYTHON "$PROJECT_DIR/app.py" > "$LOGS_DIR/flask.log" 2>&1 &
FLASK_PID=$!
echo $FLASK_PID > "$PID_DIR/flask.pid"
echo "[$(date)] Flask started (PID $FLASK_PID) → http://localhost:5001"

# ---------------------------------------------------------------------------
# Start tunnel (if configured and available)
# ---------------------------------------------------------------------------
if [ -n "$TUNNEL_CMD" ]; then
    nohup bash -c "$TUNNEL_CMD" > "$LOGS_DIR/tunnel.log" 2>&1 &
    TUNNEL_PID=$!
    echo $TUNNEL_PID > "$PID_DIR/tunnel.pid"
    echo "[$(date)] Tunnel started (PID $TUNNEL_PID) → $TUNNEL_CMD"
    echo ""
    echo "Your inventory is online. Scan QR codes with your phone to view details."
else
    echo "[$(date)] No tunnel configured. Local access only at http://localhost:5001"
    echo ""
    echo "To go online, install cloudflared or ngrok, then set tunnel_type in Settings."
fi

echo "Logs: $LOGS_DIR/"
echo ""
