#!/usr/bin/env bash
set -euo pipefail

install -Dm755 snap-assist.py "${HOME}/.local/bin/umbriel-snap-assist"
install -Dm644 umbriel-snap-assist.service "${HOME}/.config/systemd/user/umbriel-snap-assist.service"

systemctl --user daemon-reload
systemctl --user enable --now umbriel-snap-assist.service
echo "Installed and started umbriel-snap-assist.service"
