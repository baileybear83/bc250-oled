#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
#
# Installs (or updates) the bc250-oled display service and the OLED Control app.
# Run as your normal user from the repo folder; it asks for sudo when needed.
#
#   ./install.sh                     # service + app, bus 4, address 0x3C
#   OLED_BUS=5 ./install.sh          # different I2C bus (see tools/find_oled.py)
#   ./install.sh --service-only      # skip the desktop app
#   ./install.sh --app-only          # just (re)install the desktop app
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

SVC="${OLED_HOME:-/var/lib/oled-temps}"
APP="${XDG_DATA_HOME:-$HOME/.local/share}/oled-control"
BUS="${OLED_BUS:-4}"
ADDR="${OLED_ADDR:-0x3C}"
ME="$(id -un):$(id -gn)"
DO_SERVICE=1
DO_APP=1

for arg in "$@"; do
  case "$arg" in
    --service-only) DO_APP=0 ;;
    --app-only)     DO_SERVICE=0 ;;
    -h|--help)      sed -n '4,10p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "Unknown option: $arg" >&2; exit 2 ;;
  esac
done

if [ "$(id -u)" -eq 0 ]; then
  echo "Run this as your normal user, not root. It uses sudo where needed." >&2
  exit 1
fi

say() { printf '\n\033[1m== %s\033[0m\n' "$*"; }

if [ "$DO_SERVICE" -eq 1 ]; then
  say "Loading the I2C kernel modules"
  echo i2c-dev | sudo tee /etc/modules-load.d/oled-temps.conf >/dev/null
  sudo modprobe i2c-dev || true
  if [ ! -e "/dev/i2c-$BUS" ]; then
    echo "!! /dev/i2c-$BUS doesn't exist. Run 'sudo python3 tools/find_oled.py' to find"
    echo "   the right bus, then re-run with OLED_BUS=<n> ./install.sh"
    exit 1
  fi

  say "Installing the display service to $SVC"
  sudo mkdir -p "$SVC/config/layouts"
  if [ -f "$SVC/oled_temps.py" ]; then
    stamp="$(date +%Y%m%d-%H%M%S)"
    sudo cp "$SVC/oled_temps.py" "$SVC/oled_temps.py.bak-$stamp"
    echo "   previous version backed up as oled_temps.py.bak-$stamp"
  fi
  sudo install -m 644 service/oled_layout.py "$SVC/oled_layout.py"
  sudo install -m 755 service/oled_temps.py "$SVC/oled_temps.py"
  # You edit settings with the app; the service (root) only reads them.
  sudo chown -R "$ME" "$SVC/config"

  if [ ! -x "$SVC/venv/bin/python" ]; then
    say "Creating the service's Python environment"
    sudo python3 -m venv "$SVC/venv"
  fi
  sudo "$SVC/venv/bin/pip" install --quiet --upgrade pip
  sudo "$SVC/venv/bin/pip" install --quiet -r requirements.txt

  say "Installing the systemd unit (bus $BUS, address $ADDR)"
  sed -e "s|@OLED_HOME@|$SVC|g" -e "s|@OLED_BUS@|$BUS|g" -e "s|@OLED_ADDR@|$ADDR|g" \
    systemd/oled-temps.service | sudo tee /etc/systemd/system/oled-temps.service >/dev/null
  # Fedora Atomic / Bazzite: give the new files the right SELinux labels.
  if command -v restorecon >/dev/null; then
    sudo restorecon -R "$SVC" /etc/systemd/system/oled-temps.service 2>/dev/null || true
  fi
  sudo systemctl daemon-reload
  sudo systemctl enable oled-temps >/dev/null 2>&1
  sudo systemctl restart oled-temps
fi

if [ "$DO_APP" -eq 1 ]; then
  say "Installing the OLED Control app to $APP"
  mkdir -p "$APP"
  install -m 755 app/oled_control.py "$APP/oled_control.py"
  [ -x "$APP/venv/bin/python" ] || python3 -m venv "$APP/venv"
  "$APP/venv/bin/pip" install --quiet --upgrade pip
  "$APP/venv/bin/pip" install --quiet -r requirements-app.txt

  mkdir -p "$HOME/.local/share/applications"
  cat > "$HOME/.local/share/applications/oled-control.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=OLED Control
Comment=Settings and screen designer for the BC-250 OLED
Exec=env OLED_HOME=$SVC $APP/venv/bin/python $APP/oled_control.py
Icon=video-display
Terminal=false
Categories=Utility;Settings;
EOF
fi

if [ "$DO_SERVICE" -eq 1 ]; then
  sleep 2
  if systemctl is-active --quiet oled-temps; then
    say "Done. The display service is running."
  else
    echo
    echo "!! oled-temps didn't start. See:  journalctl -u oled-temps -n 30"
    exit 1
  fi
else
  say "Done."
fi
[ "$DO_APP" -eq 1 ] && echo "Open 'OLED Control' from your app launcher."
exit 0
