#!/bin/bash
# Run from any directory on a Mac with Xcode 16 or later. No signing secrets needed.
set -euo pipefail
cd "$(dirname "$0")"
out="$PWD/build"
mkdir -p "$out"
stage=$(mktemp -d "$out/package.XXXXXX")
xcodebuild -project Pocket.xcodeproj -scheme Pocket -configuration Release \
    -destination 'generic/platform=iOS' -derivedDataPath "$out/DerivedData" \
    CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO build
app="$out/DerivedData/Build/Products/Release-iphoneos/Pocket.app"
test -x "$app/Pocket"
xcrun lipo "$app/Pocket" -verify_arch arm64
plutil -lint "$app/Info.plist" "$app/PrivacyInfo.xcprivacy"
plutil -extract NSLocalNetworkUsageDescription raw "$app/Info.plist"
python3 - "$app/Info.plist" <<'PYTHON'
import plistlib, sys
with open(sys.argv[1], "rb") as stream:
    info = plistlib.load(stream)
assert sorted(info["UIDeviceFamily"]) == [1, 2]
assert info["LSSupportsOpeningDocumentsInPlace"]
assert any(entry.get("CFBundleTypeRole") == "Viewer" and
           {"public.json", "public.plain-text"}.issubset(entry.get("LSItemContentTypes", []))
           for entry in info["CFBundleDocumentTypes"])
PYTHON
test -f "$app/Assets.car"
test ! -e "$app/embedded.mobileprovision"
mkdir "$stage/Payload"
ditto "$app" "$stage/Payload/Pocket.app"
(cd "$stage" && /usr/bin/zip -qry Pocket-unsigned.ipa Payload)
/usr/bin/unzip -tq "$stage/Pocket-unsigned.ipa"
mv "$stage/Pocket-unsigned.ipa" "$out/Pocket-unsigned.ipa"
shasum -a 256 "$out/Pocket-unsigned.ipa"
