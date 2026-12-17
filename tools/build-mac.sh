#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export MACOSX_DEPLOYMENT_TARGET=13.0
target=$(rustc -vV | awk '/^host:/ {print $2}')
version=$(node -p "require('./desktop/package.json').version")
identity=${SIGN_IDENTITY:--}
ext_id=dev.gildot.osmocam.camera
sign=()
export VITE_PREVIEW=true
if [[ "$identity" != "-" ]]; then
  : "${TEAM_ID:?}" "${HOST_PROFILE:?}" "${CAMERA_PROFILE:?}"
  export VITE_PREVIEW=false
  sign=(--codesign-identity "$identity")
fi
mkdir -p build dist
swiftc -swift-version 5 -O native/main.swift -o build/OsmoCamCamera
python -m PyInstaller --clean --noconfirm --onefile --name osmocam-engine \
  --hidden-import=bleak.backends.corebluetooth.scanner \
  --hidden-import=bleak.backends.corebluetooth.client \
  --hidden-import=keyring.backends.macOS \
  ${sign[@]+"${sign[@]}"} engine.py
cp dist/osmocam-engine "desktop/src-tauri/osmocam-engine-$target"
(
  cd desktop
  npm ci
  npm run tauri -- build --bundles app
)
app=desktop/src-tauri/target/release/bundle/macos/OsmoCam.app
if [[ "$identity" != "-" ]]; then
  ext="$app/Contents/Library/SystemExtensions/$ext_id.systemextension"
  mkdir -p "$ext/Contents/MacOS"
  cp build/OsmoCamCamera "$ext/Contents/MacOS/"
  cp "$HOST_PROFILE" "$app/Contents/embedded.provisionprofile"
  cp "$CAMERA_PROFILE" "$ext/Contents/embedded.provisionprofile"
  python native/pack.py "$app" "$ext" "$version"
  codesign -f --timestamp --options runtime -s "$identity" "$app/Contents/MacOS/osmocam-engine"
  codesign -f --timestamp --options runtime -s "$identity" --entitlements build/camera.plist "$ext"
  codesign -f --timestamp --options runtime -s "$identity" --entitlements build/host.plist "$app"
  kind=Full
else
  codesign -f -s - "$app/Contents/MacOS/osmocam-engine"
  codesign -f -s - "$app"
  kind=Preview
fi
codesign --verify --deep --strict "$app"
python tests/smoke.py "$app/Contents/MacOS/osmocam-engine"
stage=$(mktemp -d "$PWD/build/dmg.XXXXXXXX")
ditto "$app" "$stage/OsmoCam.app"
ln -s /Applications "$stage/Applications"
cp LICENSE NOTICE.md "$stage/"
dmg="dist/OsmoCam-$version-$kind-$(uname -m).dmg"
hdiutil create -ov -format UDZO -volname OsmoCam -srcfolder "$stage" "$dmg"
if [[ "$identity" != "-" && -n "${NOTARY_PROFILE:-}" ]]; then
  codesign --timestamp -s "$identity" "$dmg"
  xcrun notarytool submit "$dmg" --keychain-profile "$NOTARY_PROFILE" --wait
  xcrun stapler staple "$dmg"
fi
echo "$dmg"
