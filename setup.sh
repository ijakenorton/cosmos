#!/bin/bash
# One-time system setup for ydotool (run with sudo).
# After this completes, log out and back in for group membership to apply.
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
    echo "Run this with sudo: sudo ./setup.sh"
    exit 1
fi

REAL_USER="${SUDO_USER:-$USER}"

echo "Installing python3.12-venv and ydotool..."
apt update
apt install -y python3.12-venv ydotool ydotoold

echo "Adding udev rule for /dev/uinput..."
tee /etc/udev/rules.d/60-ydotool.rules > /dev/null <<'EOF'
KERNEL=="uinput", GROUP="input", MODE="0660", OPTIONS+="static_node=uinput"
EOF
udevadm control --reload-rules
udevadm trigger

echo "Adding $REAL_USER to the input group..."
usermod -aG input "$REAL_USER"

echo "Setting up ydotoold user service..."
sudo -u "$REAL_USER" mkdir -p "/home/$REAL_USER/.config/systemd/user"
sudo -u "$REAL_USER" tee "/home/$REAL_USER/.config/systemd/user/ydotoold.service" > /dev/null <<'EOF'
[Unit]
Description=ydotool daemon

[Service]
ExecStart=/usr/bin/ydotoold
Restart=on-failure

[Install]
WantedBy=default.target
EOF

sudo -u "$REAL_USER" XDG_RUNTIME_DIR="/run/user/$(id -u "$REAL_USER")" systemctl --user daemon-reload
sudo -u "$REAL_USER" XDG_RUNTIME_DIR="/run/user/$(id -u "$REAL_USER")" systemctl --user enable --now ydotoold

echo
echo "Done. Log out and back in for the 'input' group membership to take effect,"
echo "then verify with: ydotool key super+tab"
