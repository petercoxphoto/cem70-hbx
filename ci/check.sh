#!/usr/bin/env bash
# The repo's one check: the emulator against replies a real mount gave. Downloads iOptron's firmware, as a first run would.
set -euo pipefail
cd "$(dirname "$0")/.."
venv=$(mktemp -d)
trap 'rm -rf "$venv"' EXIT
python3 -m venv "$venv"
"$venv/bin/pip" install -q "unicorn>=2.1.4"
"$venv/bin/python" -B emulator/test_hbx_emulator.py -v
