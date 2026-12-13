"""Replay saved command output; macOS/Swift/ffmpeg, no Python dependencies."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile
import textwrap


def paginate(text, columns=100, rows=23):
    if columns < 1 or rows < 1:
        raise ValueError("Page dimensions must be positive")
    lines = []
    for line in text.splitlines():
        lines.extend(textwrap.wrap(line.expandtabs(4), width=columns,
                                   replace_whitespace=False,
                                   drop_whitespace=False) or [""])
    return [lines[i:i + rows] for i in range(0, len(lines), rows)] or [[""]]


SWIFT = r'''
import AppKit
import Foundation
let args = CommandLine.arguments
let pages = try JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: args[1]))) as! [[String]]
let title = args[3]
let font = NSFont.monospacedSystemFont(ofSize: 21, weight: .regular)
for (i, lines) in pages.enumerated() {
    let image = NSImage(size: NSSize(width: 1440, height: 900))
    image.lockFocus()
    NSColor(calibratedRed: 0.045, green: 0.055, blue: 0.075, alpha: 1).setFill()
    NSRect(x: 0, y: 0, width: 1440, height: 900).fill()
    let attrs: [NSAttributedString.Key: Any] = [.font: font, .foregroundColor: NSColor.white]
    let green: [NSAttributedString.Key: Any] = [.font: font, .foregroundColor: NSColor.systemGreen]
    (title as NSString).draw(at: NSPoint(x: 36, y: 842), withAttributes: green)
    ("SAVED COMMAND OUTPUT REPLAY | page \(i+1)/\(pages.count)" as NSString).draw(at: NSPoint(x: 36, y: 802), withAttributes: green)
    for (j, line) in lines.enumerated() {
        (line as NSString).draw(at: NSPoint(x: 36, y: 750 - j*29), withAttributes: attrs)
    }
    image.unlockFocus()
    let bitmap = NSBitmapImageRep(data: image.tiffRepresentation!)!
    try bitmap.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: "\(args[2])/frame-\(i).png"))
}
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--title", default="Day 26 - ИМИТАЦИЯ / SIMULATION")
    parser.add_argument("--seconds", type=float, default=12)
    args = parser.parse_args()
    if args.seconds <= 0:
        parser.error("--seconds must be positive")
    pages = paginate(args.log.read_text())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="day26-video-") as directory:
        root = Path(directory)
        (root / "pages.json").write_text(json.dumps(pages, ensure_ascii=False))
        (root / "render.swift").write_text(SWIFT)
        subprocess.run(["swift", str(root / "render.swift"), str(root / "pages.json"),
                        str(root), args.title], check=True)
        concat = "".join(f"file 'frame-{i}.png'\nduration {args.seconds}\n"
                         for i in range(len(pages)))
        concat += f"file 'frame-{len(pages)-1}.png'\n"
        (root / "frames.txt").write_text(concat)
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                        "-f", "concat", "-safe", "0", "-i", str(root / "frames.txt"),
                        "-r", "15", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-movflags", "+faststart", str(args.output.resolve())], check=True)


if __name__ == "__main__":
    main()
