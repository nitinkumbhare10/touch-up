#!/usr/bin/env bash
# TouchUp Studio installer for Linux (Ubuntu / Debian based distros)
set -euo pipefail
cd "$(dirname "$0")"

echo "==> System packages (python3-tk, ffmpeg, zenity) install ho rahe hain..."
sudo apt-get update
sudo apt-get install -y python3 python3-tk python3-venv python3-pip ffmpeg zenity

echo "==> Virtual environment bana rahe hain..."
python3 -m venv .venv

echo "==> Python dependencies install ho rahe hain..."
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt

echo ""
echo "✔ Install complete. Ab chalan ke liye:  ./run.sh"
