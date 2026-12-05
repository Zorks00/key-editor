#!/usr/bin/env bash
# Remove Key Editor.  sudo scripts/uninstall.sh [--purge]   (--purge also deletes settings)
set -euo pipefail
if [[ $EUID -ne 0 ]]; then echo "Please run with sudo: sudo $0" >&2; exit 1; fi
systemctl disable --now keyeditord.service 2>/dev/null || true
# Files left by an earlier app ID (io.github.<old name>.KeyEditor): remove every match of
# the pattern except the current ID.
NEW_ID=io.github.zorks00.KeyEditor
for old in /etc/dbus-1/system.d/io.github.*.KeyEditor.conf \
           /usr/share/polkit-1/actions/io.github.*.KeyEditor.policy \
           /usr/local/share/applications/io.github.*.KeyEditor.desktop \
           /usr/local/share/icons/hicolor/scalable/apps/io.github.*.KeyEditor.svg; do
    case "$old" in *"$NEW_ID"* | *"*"*) ;; *) rm -f "$old" ;; esac
done
rm -f /etc/systemd/system/keyeditord.service \
      /etc/dbus-1/system.d/io.github.zorks00.KeyEditor.conf \
      /usr/share/polkit-1/actions/io.github.zorks00.KeyEditor.policy \
      /usr/local/share/applications/io.github.zorks00.KeyEditor.desktop \
      /usr/local/share/icons/hicolor/scalable/apps/io.github.zorks00.KeyEditor.svg \
      /usr/local/bin/keyedit /usr/local/bin/key-editor /etc/modules-load.d/key-editor.conf
rm -rf /opt/key-editor
systemctl daemon-reload
systemctl reload dbus-broker.service 2>/dev/null || systemctl reload dbus.service || true
[[ "${1:-}" == "--purge" ]] && rm -rf /etc/key-editor
echo "Removed Key Editor. Every key works normally again."
