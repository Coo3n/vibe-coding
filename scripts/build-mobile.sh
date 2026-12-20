#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SDK="$(xcrun --sdk iphonesimulator --show-sdk-path)"
APP="$ROOT/apps/mobile/build/Mayak.app"
mkdir -p "$APP" "$ROOT/results"
xcrun swiftc -parse-as-library -O -sdk "$SDK" -target arm64-apple-ios17.0-simulator "$ROOT/apps/mobile/Mayak.swift" -o "$APP/Mayak"
cp "$ROOT/apps/mobile/Info.plist" "$APP/Info.plist"
codesign --force --sign - "$APP"
ditto -c -k --sequesterRsrc --keepParent "$APP" "$ROOT/results/mobile-simulator.zip"
echo "Built arm64 iOS Simulator app: $APP"
echo "Artifact (not an iPhone IPA): $ROOT/results/mobile-simulator.zip"
