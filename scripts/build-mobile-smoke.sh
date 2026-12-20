#!/bin/bash
# Checks the exact native API model on macOS, not simulated iOS UI behavior.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TEMP="$(mktemp -d "${TMPDIR:-/tmp}/mayak-native-smoke.XXXXXX")"
trap 'rm -f "$TEMP/Smoke.swift" "$TEMP/Smoke"; rmdir "$TEMP"' EXIT
sed '/^@main struct MayakApp/,$d' "$ROOT/apps/mobile/Mayak.swift" > "$TEMP/Smoke.swift"
cat >> "$TEMP/Smoke.swift" <<'SWIFT'
@main struct NativeSmoke {
    @MainActor static func main() async {
        let model = BookingModel()
        model.endpoint = ProcessInfo.processInfo.environment["MAYAK_API_URL"] ?? "http://localhost:8131"
        await model.loadSpaces()
        precondition(model.error == nil, model.error ?? "")
        precondition(model.spaces.count == 3, "Expected three rooms")
        let date = "\(Int.random(in: 2050...7999))-12-\(Int.random(in: 10...28))"
        await model.send("Забронируй комнату на 6 человек \(date) в 17:00")
        precondition(model.error == nil, model.error ?? "")
        precondition(model.pending != nil, "Missing explicit confirmation action")
        precondition(!model.tools.isEmpty, "Missing tool evidence")
        await model.confirm()
        precondition(model.error == nil, model.error ?? "")
        precondition(model.pending == nil, "Confirmation not cleared")
        print("PASS: native URLSession spaces → chat → explicit confirmation; 3 rooms; tools decoded")
        model.endpoint = "http://localhost:1"
        await model.loadSpaces()
        precondition(model.error != nil, "Missing network error")
        print("PASS: unavailable API produces a meaningful native error")
    }
}
SWIFT
xcrun swiftc -parse-as-library "$TEMP/Smoke.swift" -o "$TEMP/Smoke"
"$TEMP/Smoke"
