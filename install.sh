#!/usr/bin/env bash
# Installation script for Telegram Group MCP Server
# Sets up virtualenv, installs dependencies, and configures Claude Cowork desktop extension.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
VENV_DIR="$SCRIPT_DIR/.venv"
COWORK_CONFIG_DIR="$HOME/.config/claude"
COWORK_CONFIG="$COWORK_CONFIG_DIR/desktop_extensions.json"

echo "=== Telegram Group MCP Server — Installation ==="
echo ""

# ── 1. Check prerequisites ──────────────────────────────────────────────────

if ! command -v python3 &>/dev/null; then
    echo "❌ Python 3 is required. Install it first."
    exit 1
fi

PYTHON_VERSION=$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')
PYTHON_MAJOR=$(echo "$PYTHON_VERSION" | cut -d. -f1)
PYTHON_MINOR=$(echo "$PYTHON_VERSION" | cut -d. -f2)

if [ "$PYTHON_MAJOR" -lt 3 ] || { [ "$PYTHON_MAJOR" -eq 3 ] && [ "$PYTHON_MINOR" -lt 11 ]; }; then
    echo "❌ Python 3.11+ is required (found $PYTHON_VERSION)"
    exit 1
fi

echo "✓ Python $PYTHON_VERSION detected"

# ── 2. Create virtualenv and install dependencies ───────────────────────────

if [ ! -d "$VENV_DIR" ]; then
    echo "→ Creating virtual environment..."
    python3 -m venv "$VENV_DIR"
fi

echo "→ Installing dependencies..."
"$VENV_DIR/bin/pip" install --quiet --upgrade pip
"$VENV_DIR/bin/pip" install --quiet -e "$SCRIPT_DIR"
"$VENV_DIR/bin/pip" install --quiet -e "$SCRIPT_DIR[dev]"

echo "✓ Dependencies installed"

# ── 3. Check .env ───────────────────────────────────────────────────────────

if [ ! -f "$SCRIPT_DIR/.env" ]; then
    echo ""
    echo "⚠️  No .env file found. Creating from template..."
    cp "$SCRIPT_DIR/.env.example" "$SCRIPT_DIR/.env"
    echo "→ Edit $SCRIPT_DIR/.env with your TELEGRAM_BOT_TOKEN and TELEGRAM_GROUP_ID"
    echo ""
fi

# ── 4. Create data directory ────────────────────────────────────────────────

mkdir -p "$SCRIPT_DIR/data"

# ── 5. Source .env to get values for Cowork config ──────────────────────────

set -a
source "$SCRIPT_DIR/.env"
set +a

# ── 6. Configure Claude Cowork desktop extension ───────────────────────────

echo "→ Configuring Claude Cowork desktop extension..."

mkdir -p "$COWORK_CONFIG_DIR"

PYTHON_PATH="$VENV_DIR/bin/python"

# Build the new entry
NEW_ENTRY=$(cat <<ENDJSON
{
  "telegram-group": {
    "command": "$PYTHON_PATH",
    "args": ["-m", "src"],
    "cwd": "$SCRIPT_DIR",
    "env": {
      "TELEGRAM_BOT_TOKEN": "${TELEGRAM_BOT_TOKEN:-your_bot_token_here}",
      "TELEGRAM_GROUP_ID": "${TELEGRAM_GROUP_ID:--1001234567890}"
    }
  }
}
ENDJSON
)

if [ -f "$COWORK_CONFIG" ]; then
    # Merge with existing config
    if command -v python3 &>/dev/null; then
        python3 -c "
import json, sys
with open('$COWORK_CONFIG') as f:
    config = json.load(f)
new = json.loads('''$NEW_ENTRY''')
config.update(new)
with open('$COWORK_CONFIG', 'w') as f:
    json.dump(config, f, indent=2)
"
        echo "✓ Merged telegram-group into existing Cowork config"
    fi
else
    echo "$NEW_ENTRY" > "$COWORK_CONFIG"
    echo "✓ Created Cowork config at $COWORK_CONFIG"
fi

# ── Done ────────────────────────────────────────────────────────────────────

echo ""
echo "=== Installation complete ==="
echo ""
echo "Next steps:"
echo "  1. Edit .env with your TELEGRAM_BOT_TOKEN and TELEGRAM_GROUP_ID"
echo "  2. Restart Claude Cowork to load the new extension"
echo "  3. The Telegram tools will appear in Cowork's tool list"
echo ""
echo "To test manually:"
echo "  $VENV_DIR/bin/python -m src"
echo ""
