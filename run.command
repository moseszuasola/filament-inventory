#!/bin/bash
# =============================================================================
# Filament Inventory — macOS double-click launcher
# Place this in the filament-inventory/ folder. Double-click to start.
# =============================================================================

cd "$(dirname "$0")"

# Open a Terminal window and run the background launcher
echo "============================================"
echo "  3D Filament Inventory System"
echo "============================================"
echo ""
echo "Starting server + tunnel (if configured)..."
echo ""

scripts/launch.sh

echo ""
echo "  → Local:  http://localhost:5001"
echo "  → To stop: run scripts/stop.sh"
echo ""
read -p "Press Enter to close this window..."
