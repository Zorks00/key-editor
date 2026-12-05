#!/usr/bin/env bash
# Install Key Editor from this folder (a source checkout or a release archive).
#   sudo scripts/install.sh        undo with: sudo scripts/uninstall.sh
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
    echo "Please run with sudo: sudo $0" >&2
    exit 1
fi

SRC="$(cd "$(dirname "$0")/.." && pwd)"
PREFIX=/opt/key-editor
VERSION="$(sed -n 's/^version = "\(.*\)"/\1/p' "$SRC/pyproject.toml")"

echo "==> Making sure python-evdev is available"
if ! python3 -c "import evdev" 2>/dev/null; then
    if command -v dnf >/dev/null; then dnf install -y python3-evdev
    elif command -v apt-get >/dev/null; then apt-get install -y python3-evdev
    elif command -v pacman >/dev/null; then pacman -S --noconfirm python-evdev
    fi
fi

echo "==> Creating $PREFIX/venv"
# System packages are visible only for python-evdev; Qt is installed privately below.
python3 -m venv --clear --system-site-packages "$PREFIX/venv"
"$PREFIX/venv/bin/pip" install --quiet --upgrade pip

echo "==> Installing Key Editor $VERSION (downloads about 90 MB of Qt the first time)"
BUILD="$(mktemp -d)"
trap 'rm -rf "$BUILD"' EXIT
cp -r "$SRC/pyproject.toml" "$SRC/README.md" "$SRC/LICENSE" "$SRC/src" "$BUILD/"
"$PREFIX/venv/bin/pip" install --quiet --no-cache-dir --prefer-binary "$BUILD[gui]"

echo "==> Keeping only the parts of Qt that Key Editor uses"
# If the trimmed Qt fails its check, the untrimmed one is put back so the app always starts.
if ! "$PREFIX/venv/bin/python" -I "$SRC/scripts/trim_qt.py" "$PREFIX/venv"; then
    echo "    Keeping the full Qt instead."
    "$PREFIX/venv/bin/pip" install --quiet --no-cache-dir --force-reinstall --no-deps PySide6-Essentials
fi
echo "$VERSION" > "$PREFIX/VERSION"
install -Dm755 "$SRC/scripts/uninstall.sh" "$PREFIX/uninstall.sh"

# Files left by an earlier app ID (io.github.<old name>.KeyEditor): remove every match of
# the pattern except the current ID.
NEW_ID=io.github.zorks00.KeyEditor
for old in /etc/dbus-1/system.d/io.github.*.KeyEditor.conf \
           /usr/share/polkit-1/actions/io.github.*.KeyEditor.policy \
           /usr/local/share/applications/io.github.*.KeyEditor.desktop \
           /usr/local/share/icons/hicolor/scalable/apps/io.github.*.KeyEditor.svg; do
    case "$old" in *"$NEW_ID"* | *"*"*) ;; *) rm -f "$old" ;; esac
done

echo "==> Installing system files"
sed "s|^ExecStart=.*|ExecStart=$PREFIX/venv/bin/keyeditord|" \
    "$SRC/data/keyeditord.service" > /etc/systemd/system/keyeditord.service
install -Dm644 "$SRC/data/io.github.zorks00.KeyEditor.conf" \
    /etc/dbus-1/system.d/io.github.zorks00.KeyEditor.conf
install -Dm644 "$SRC/data/io.github.zorks00.KeyEditor.policy" \
    /usr/share/polkit-1/actions/io.github.zorks00.KeyEditor.policy
install -Dm644 "$SRC/data/io.github.zorks00.KeyEditor.desktop" \
    /usr/local/share/applications/io.github.zorks00.KeyEditor.desktop
install -Dm644 "$SRC/src/keyeditor/gui/key-editor.svg" \
    /usr/local/share/icons/hicolor/scalable/apps/io.github.zorks00.KeyEditor.svg
ln -sf "$PREFIX/venv/bin/keyedit" /usr/local/bin/keyedit
ln -sf "$PREFIX/venv/bin/key-editor" /usr/local/bin/key-editor
echo uinput > /etc/modules-load.d/key-editor.conf
modprobe uinput 2>/dev/null || true

echo "==> Starting the service"
systemctl reload dbus-broker.service 2>/dev/null || systemctl reload dbus.service
systemctl daemon-reload
systemctl enable --now keyeditord.service
systemctl restart keyeditord.service
echo
echo "Done. Open \"Key Editor\" from your app menu, or try:  keyedit --help"
