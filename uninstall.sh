#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Removes the bc250-oled service and the OLED Control app.
#   ./uninstall.sh            # keeps your settings and custom screens
#   ./uninstall.sh --purge    # removes those too
set -euo pipefail

SVC="${OLED_HOME:-/var/lib/oled-temps}"
APP="${XDG_DATA_HOME:-$HOME/.local/share}/oled-control"
PURGE=0
[ "${1:-}" = "--purge" ] && PURGE=1

sudo systemctl disable --now oled-temps 2>/dev/null || true
sudo rm -f /etc/systemd/system/oled-temps.service /etc/modules-load.d/oled-temps.conf
sudo systemctl daemon-reload

if [ "$PURGE" -eq 1 ]; then
  sudo rm -rf "$SVC"
else
  sudo find "$SVC" -mindepth 1 -maxdepth 1 ! -name config -exec rm -rf {} + 2>/dev/null || true
  echo "Kept your settings in $SVC/config (use --purge to remove them)."
fi

rm -rf "$APP"
rm -f "$HOME/.local/share/applications/oled-control.desktop"
echo "Uninstalled."
