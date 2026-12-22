#!/usr/bin/env bash
# Fetch or update the installer and add it to the desktop menu.
set -euo pipefail

repo=https://github.com/k2exe/k2exe-rpi-config.git
dir="$HOME/k2exe-rpi-config"

sudo apt-get update
sudo apt-get -y install git curl ca-certificates python3 python3-tk whiptail

if [ -d "$dir/.git" ]; then
  git -C "$dir" pull --ff-only
else
  git clone "$repo" "$dir"
fi

apps="$HOME/.local/share/applications"
mkdir -p "$apps"
cat > "$apps/k2exe-installer.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=K2EXE Ham Radio Installer
Comment=Install and update amateur radio software
Exec="$dir/k2exe-installer"
Icon=system-software-install
Categories=Network;HamRadio;
Terminal=false
DESKTOP

echo "Done. Start it from the menu, or run: $dir/k2exe-installer"
