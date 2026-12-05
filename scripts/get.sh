#!/usr/bin/env bash
# One-line install (published with every release as install.sh):
#   curl -fsSL https://github.com/Zorks00/key-editor/releases/latest/download/install.sh | sudo bash
# Downloads the latest Key Editor, runs its installer, then removes the download.
set -euo pipefail

if [[ $(id -u) -ne 0 ]]; then
    echo "Please run it with sudo:  curl -fsSL https://github.com/Zorks00/key-editor/releases/latest/download/install.sh | sudo bash" >&2
    exit 1
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
echo "==> Downloading Key Editor"
curl -fsSL "https://github.com/Zorks00/key-editor/releases/latest/download/key-editor.tar.gz" | tar xz -C "$TMP"
bash "$TMP"/key-editor-*/scripts/install.sh
