#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$REPO_DIR/.venv"
BIN_DIR="$HOME/.local/bin"

echo "==> Setting up ptt-agent in $REPO_DIR"

if ! command -v python3 >/dev/null 2>&1; then
    echo "Error: python3 is required (3.11+)." >&2
    exit 1
fi

if ! (ldconfig -p 2>/dev/null || /sbin/ldconfig -p 2>/dev/null) | grep -qi libportaudio; then
    echo "Note: libportaudio2 not found. Install it with: sudo apt install libportaudio2 xclip"
fi

if [ ! -d "$VENV_DIR" ]; then
    python3 -m venv "$VENV_DIR"
fi

"$VENV_DIR/bin/pip" install --upgrade pip >/dev/null
"$VENV_DIR/bin/pip" install -e "$REPO_DIR"

mkdir -p "$BIN_DIR"
ln -sf "$VENV_DIR/bin/ptt-agent" "$BIN_DIR/ptt-agent"
"$VENV_DIR/bin/ptt-agent" --init-config

if [ "${1:-}" = "--systemd" ]; then
    UNIT_DIR="$HOME/.config/systemd/user"
    mkdir -p "$UNIT_DIR"
    systemctl --user import-environment DISPLAY XAUTHORITY XDG_RUNTIME_DIR 2>/dev/null || true
    cat > "$UNIT_DIR/ptt-agent.service" <<EOF
[Unit]
Description=Push-to-Talk Voice Dictation for AI Agents
After=graphical-session.target sound.target

[Service]
Type=simple
Environment=DISPLAY=${DISPLAY:-:0}
ExecStart=$VENV_DIR/bin/ptt-agent
Restart=on-failure
RestartSec=2

[Install]
WantedBy=default.target
EOF
    systemctl --user daemon-reload
    systemctl --user enable --now ptt-agent.service
    echo "==> Installed and started systemd user service: ptt-agent.service"
    echo "    Logs: journalctl --user -u ptt-agent.service -f"
else
    echo ""
    echo "==> Done! Run 'ptt-agent' to start (or re-run './install.sh --systemd' to auto-start on login)."
    echo "    Config: ~/.config/ptt-agent/config.toml"
fi
