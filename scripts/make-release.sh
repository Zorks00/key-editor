#!/usr/bin/env bash
# Build the release archive that Fan Editor's "Install" button downloads.
#   scripts/make-release.sh   ->  dist/key-editor-VERSION.tar.gz and its SHA-256
set -euo pipefail
cd "$(dirname "$0")/.."
VERSION="$(sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml)"
mkdir -p dist
git archive --format=tar --prefix="key-editor-$VERSION/" HEAD | gzip -n -9 > "dist/key-editor-$VERSION.tar.gz"
# Same file under a fixed name, so the README's download link always gets the latest release.
cp "dist/key-editor-$VERSION.tar.gz" "dist/key-editor.tar.gz"
cp scripts/get.sh dist/install.sh  # the one-line installer in the README
sha256sum "dist/key-editor-$VERSION.tar.gz"
echo "Publish: gh release create v$VERSION dist/key-editor-$VERSION.tar.gz dist/key-editor.tar.gz dist/install.sh"
