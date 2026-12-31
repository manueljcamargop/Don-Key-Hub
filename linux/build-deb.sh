#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
VERSION="${1:-1.0.7}"
PKG_NAME="don-key-hub"
ARCH="amd64"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

STAGE="$WORK/${PKG_NAME}_${VERSION}_${ARCH}"
mkdir -p "$STAGE/DEBIAN"
mkdir -p "$STAGE/opt/don-key-hub"
mkdir -p "$STAGE/usr/bin"
mkdir -p "$STAGE/usr/share/applications"
mkdir -p "$STAGE/usr/share/icons/hicolor/256x256/apps"

cp "$ROOT_DIR/linux/donkey_hub.py" "$STAGE/opt/don-key-hub/donkey_hub.py"
chmod 755 "$STAGE/opt/don-key-hub/donkey_hub.py"
cp "$ROOT_DIR/src/DonKeyHub.App/Assets/app.png" "$STAGE/opt/don-key-hub/app.png"
cp "$ROOT_DIR/src/DonKeyHub.App/Assets/app.png" "$STAGE/usr/share/icons/hicolor/256x256/apps/don-key-hub.png"

cat > "$STAGE/usr/bin/don-key-hub" <<'EOF'
#!/usr/bin/env bash
exec python3 /opt/don-key-hub/donkey_hub.py "$@"
EOF
chmod 755 "$STAGE/usr/bin/don-key-hub"

cat > "$STAGE/usr/share/applications/don-key-hub.desktop" <<EOF
[Desktop Entry]
Name=Don-Key Hub
Comment=Instalador y actualizador de plugins VST3 Don-Key Audio
Exec=don-key-hub
Icon=don-key-hub
Terminal=false
Type=Application
Categories=AudioVideo;Audio;Music;
StartupNotify=true
StartupWMClass=don-key-hub
EOF

cat > "$STAGE/DEBIAN/control" <<EOF
Package: ${PKG_NAME}
Version: ${VERSION}
Section: sound
Priority: optional
Architecture: ${ARCH}
Depends: python3, python3-pyqt6, 7zip | p7zip-full
Maintainer: Manuel Camargo <don-key-audio@users.noreply.github.com>
Description: Don-Key Hub - Instalador y actualizador de plugins VST3 para Linux
 Instala, actualiza y desinstala los plugins VST3 de Don-Key Audio en ~/.vst3/
 verificando hash SHA-256 desde GitHub Releases y bancos de samples de piano.
EOF

mkdir -p "$ROOT_DIR/dist"
OUT="$ROOT_DIR/dist/${PKG_NAME}_${VERSION}_${ARCH}.deb"
dpkg-deb --build --root-owner-group "$STAGE" "$OUT"
(cd "$ROOT_DIR/dist" && sha256sum "$(basename "$OUT")" > "$(basename "$OUT").sha256")
ls -lh "$OUT" "$OUT.sha256"
