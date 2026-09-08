#!/bin/zsh
# Compila Sonda.app y la deja en macapp/dist/Sonda.app
set -e
cd "$(dirname "$0")/SondaApp"
swift build -c release 2>&1 | tail -3
APP="../dist/Sonda.app"
rm -rf "$APP"; mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp .build/release/SondaApp "$APP/Contents/MacOS/Sonda"
cp ../Info.plist "$APP/Contents/Info.plist"
codesign --force --deep --sign - "$APP" 2>/dev/null || true
echo "listo: $(cd ..; pwd)/dist/Sonda.app"
