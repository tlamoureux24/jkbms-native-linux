#!/bin/bash
# Build the AppImage: one file with Python, Qt and the application inside.
#
#   packaging/appimage/build.sh [output directory]
#
# Run it on the oldest distribution to support, since the result needs a glibc
# at least as recent as the one it was built with. Releases use Ubuntu 22.04,
# with the packages listed in apt-packages.txt.
set -euo pipefail

id=io.github.tlamoureux24.JkBmsNative
root=$(cd "$(dirname "$0")/../.." && pwd)
out=$(mkdir -p "${1:-$root/dist}" && cd "${1:-$root/dist}" && pwd)
version=$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' "$root/src/jkbms_native/__init__.py")
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"

fetch() { # url, sha256, file
  curl -fsSL --retry 3 -o "$3" "$1"
  echo "$2  $3" | sha256sum --check --quiet
}
github=https://github.com/AppImage
fetch $github/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage \
  ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0 appimagetool
fetch $github/type2-runtime/releases/download/20251108/runtime-x86_64 \
  2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d runtime
chmod +x appimagetool

python3 -m venv venv
venv/bin/pip install --quiet --disable-pip-version-check -r "$root/packaging/appimage/requirements.txt"
venv/bin/pyinstaller --noconfirm --log-level WARN --name jkbms-native \
  --paths "$root/src" --add-data "$root/src/jkbms_native/icon.svg:jkbms_native" \
  --hidden-import PyQt6.QtSvg "$root/packaging/appimage/entry.py"

mkdir -p AppDir/usr/share/{applications,icons/hicolor/scalable/apps,licenses/jkbms-native-linux}
mv dist/jkbms-native AppDir/usr/bin
# It would load the GTK of the host next to the libraries bundled here.
rm AppDir/usr/bin/_internal/PyQt6/Qt6/plugins/platformthemes/libqgtk3.so
cp "$root/packaging/$id.desktop" AppDir/
cp "$root/packaging/$id.desktop" AppDir/usr/share/applications/
cp "$root/src/jkbms_native/icon.svg" "AppDir/$id.svg"
cp "$root/src/jkbms_native/icon.svg" "AppDir/usr/share/icons/hicolor/scalable/apps/$id.svg"
cp "$root/LICENSE" AppDir/usr/share/licenses/jkbms-native-linux/
ln -s "$id.svg" AppDir/.DirIcon
ln -s usr/bin/jkbms-native AppDir/AppRun

# Extracted rather than mounted: containers have no FUSE.
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 ./appimagetool --no-appstream --runtime-file runtime \
  AppDir "$out/jkbms-native-linux-$version-x86_64.AppImage"
