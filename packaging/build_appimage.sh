#!/usr/bin/env bash
# Build a self-contained TouchUp Studio AppImage.
#
# No sudo needed: downloadable Python (with tkinter), appimagetool and the
# AppImage runtime are cached under ~/.cache/touchup-build.
#
#   ./packaging/build_appimage.sh
#   -> dist/TouchUp-Studio-1.0.0-x86_64.AppImage
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$PWD"

APP_NAME="TouchUp-Studio"
APP_VERSION="1.0.0"
ARCH="x86_64"

# python-build-standalone: portable CPython that ships tkinter + Tcl/Tk.
PBS_TAG="20261124"
PBS_PY="3.12.16"
PBS_ASSET="cpython-${PBS_PY}+${PBS_TAG}-x86_64-unknown-linux-gnu-install_only.tar.gz"

CACHE="${XDG_CACHE_HOME:-$HOME/.cache}/touchup-build"
mkdir -p "$CACHE" dist
WORK="$(mktemp -d /tmp/touchup-appimage.XXXXXX)"
trap 'rm -rf "$WORK"' EXIT

fetch() { # url dest
    if [ ! -f "$2" ]; then
        echo "==> downloading $(basename "$2")"
        curl -fL --retry 3 --max-time 600 -o "$2" "$1"
    fi
}

echo "==> bundling Python (tkinter included)"
fetch "https://github.com/astral-sh/python-build-standalone/releases/download/${PBS_TAG}/${PBS_ASSET}" \
      "$CACHE/$PBS_ASSET"
tar xzf "$CACHE/$PBS_ASSET" -C "$WORK"
PY="$WORK/python/bin/python3"

echo "==> installing customtkinter + pillow"
PYTHONNOUSERSITE=1 "$PY" -m pip install --no-user --no-cache-dir --quiet \
    customtkinter pillow

# The portable CPython ships Tk 9 built WITHOUT Xft: it can only use old X11
# bitmap fonts, which look pixelated. Bundle the distro's Xft-enabled Tk 8.6
# (fontconfig + antialiasing) and point the interpreter at it.
echo "==> bundling Xft Tk 8.6 (crisp, antialiased UI fonts)"
TK_CACHE="$CACHE/tk86"
mkdir -p "$TK_CACHE"
UBUNTU_POOL="https://archive.ubuntu.com/ubuntu/pool/main"
fetch_deb() { # filename relative-url
    if [ ! -f "$TK_CACHE/$1" ]; then
        echo "==> downloading $1"
        curl -fL --retry 3 --max-time 300 -o "$TK_CACHE/$1" "$UBUNTU_POOL/$2"
    fi
}
fetch_deb libtk8.6_8.6.14-1build1_amd64.deb  t/tk8.6/libtk8.6_8.6.14-1build1_amd64.deb
fetch_deb libtcl8.6_8.6.14+dfsg-1build1_amd64.deb t/tcl8.6/libtcl8.6_8.6.14+dfsg-1build1_amd64.deb
fetch_deb tk8.6_8.6.14-1build1_amd64.deb     t/tk8.6/tk8.6_8.6.14-1build1_amd64.deb
fetch_deb tcl8.6_8.6.14+dfsg-1build1_amd64.deb t/tcl8.6/tcl8.6_8.6.14+dfsg-1build1_amd64.deb
fetch_deb tk8.6-blt2.5_2.5.3+dfsg-7build1_amd64.deb b/blt/tk8.6-blt2.5_2.5.3+dfsg-7build1_amd64.deb
fetch_deb python3-tk_3.12.3-0ubuntu1_amd64.deb p/python3-stdlib-extensions/python3-tk_3.12.3-0ubuntu1_amd64.deb

TK_EX="$WORK/tk86"
mkdir -p "$TK_EX"
for deb in "$TK_CACHE"/*.deb; do dpkg-deb -x "$deb" "$TK_EX"; done

echo "==> assembling AppDir"
APPDIR="$WORK/AppDir"
mkdir -p "$APPDIR/usr/bin" "$APPDIR/usr/share/touchup"
cp -a "$WORK/python" "$APPDIR/python"
rm -rf \
    "$APPDIR/python/lib/python3.12/test" \
    "$APPDIR/python/include" \
    "$APPDIR/python/share" \
    "$APPDIR/python/lib/python3.12/site-packages/pip" \
    "$APPDIR/python/lib/python3.12/site-packages/pip-"*.dist-info

cp main.py README.md "$APPDIR/usr/share/touchup/"
cp -a touchup "$APPDIR/usr/share/touchup/"
find "$APPDIR/usr/share/touchup" -name __pycache__ -type d -prune -exec rm -rf {} +

for tool in ffmpeg ffprobe; do
    src="$(command -v "$tool" || true)"
    if [ -z "$src" ]; then
        echo "✖ $tool not found in PATH — install ffmpeg first." >&2
        exit 1
    fi
    cp "$src" "$APPDIR/usr/bin/"
done

# Tk 8.6 runtime: libs + tcl/tk scripts + the matching _tkinter extension.
TK_BUNDLE="$APPDIR/usr/lib/tk86"
mkdir -p "$TK_BUNDLE/pylib"
cp -a "$TK_EX/usr/lib/x86_64-linux-gnu/libtk8.6.so"* "$TK_BUNDLE/"
cp -a "$TK_EX/usr/lib/x86_64-linux-gnu/libtcl8.6.so"* "$TK_BUNDLE/"
cp -a "$TK_EX/usr/lib/libBLT"*.so* "$TK_BUNDLE/" 2>/dev/null || true
cp -a "$TK_EX/usr/lib/python3.12/lib-dynload/_tkinter"*.so "$TK_BUNDLE/pylib/"
cp -a "$TK_EX/usr/share/tcltk/tcl8.6" "$TK_BUNDLE/tcl8.6"
cp -a "$TK_EX/usr/share/tcltk/tk8.6" "$TK_BUNDLE/tk8.6"

install -m 755 packaging/AppRun "$APPDIR/AppRun"
install -m 644 packaging/touchup-studio.desktop "$APPDIR/touchup-studio.desktop"
PYTHONNOUSERSITE=1 "$APPDIR/python/bin/python3" packaging/mkicon.py \
    "$APPDIR/touchup-studio.png"

echo "==> fetching appimagetool + runtime"
fetch "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage" \
      "$CACHE/appimagetool.AppImage"
fetch "https://github.com/AppImage/type2-runtime/releases/download/continuous/runtime-x86_64" \
      "$CACHE/runtime-x86_64"
chmod +x "$CACHE/appimagetool.AppImage"

# Extract appimagetool (avoids FUSE and its own runtime download, which hangs).
( cd "$WORK" && "$CACHE/appimagetool.AppImage" --appimage-extract >/dev/null )
TOOLBIN="$WORK/squashfs-root/usr/bin/appimagetool"

echo "==> building squashfs + AppImage"
OUT="dist/${APP_NAME}-${APP_VERSION}-${ARCH}.AppImage"
PATH="$WORK/squashfs-root/usr/bin:$PATH" ARCH="$ARCH" "$TOOLBIN" \
    --no-appstream --runtime-file "$CACHE/runtime-x86_64" "$APPDIR" "$OUT"

echo ""
echo "✔ done: $ROOT/$OUT"
