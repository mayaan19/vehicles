#!/usr/bin/env bash
# Rebuilds the modelling toolchain on a fresh Debian/Ubuntu machine with Python 3.11 and Node 20.
set -e
cd "$(dirname "$0")/.."
sudo apt-get update -qq && sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq libxrender1 libxi6 libxkbcommon0 libgl1 libegl1 libsm6 libxxf86vm1 libxfixes3 libgomp1 fonts-dejavu-core
pip3 install --break-system-packages "bpy>=4.5,<5" numpy pillow
npm install
npx playwright install chromium && sudo npx playwright install-deps chromium
mkdir -p .work
