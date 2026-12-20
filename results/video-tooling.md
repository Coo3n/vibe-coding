# Browser recording tooling — days 31–35

**All five app recordings completed after explicit UI-owner readiness permission.** Each is 46 seconds, 1440×900, H.264, 1,150 frames. All planned browser interactions were performed, with no page errors.

| Recording | Bytes | Actions |
|---|---:|---:|
| `results/day31/demo.mp4` | 1,036,690 | 9 |
| `results/day32/demo.mp4` | 1,027,156 | 9 |
| `results/day33/demo.mp4` | 726,613 | 6 |
| `results/day34/demo.mp4` | 637,344 | 5 |
| `results/day35/demo.mp4` | 674,097 | 5 |

Each video has a sibling `demo.mp4.json` action/verification report. Fresh ffprobe verification confirmed all five durations at 46.000 seconds. Control frames `results/video-tooling-day31.jpg` and `results/video-tooling-day35.jpg` were visually checked: confirmed meeting-room booking and actual team comparison results, respectively. Demo-data/provider labels remain visible.

## Run from the shared worktree

```sh
node scripts/record-demo.mjs --check
node scripts/record-demo.mjs --day31 --output results/day31/demo.mp4
node scripts/record-demo.mjs --day32 --output results/day32/demo.mp4
node scripts/record-demo.mjs --day33 --output results/day33/demo.mp4
node scripts/record-demo.mjs --day34 --output results/day34/demo.mp4
node scripts/record-demo.mjs --day35 --output results/day35/demo.mp4
```

Default URL: `http://localhost:8131`; override with `--url` for the local server. Default duration: **46 seconds**, configurable with `--duration 42` through `55`. Default viewport: **1440×900**. `--mobile` captures **430×900 responsive web**, explicitly captioned as mobile web, never native. `--headed` shows the recording browser. `--plan` prints the timeline without opening a browser. Existing output videos are not overwritten.

## Actual dependencies found (no downloads)

- Node: `/opt/homebrew/bin/node`
- Playwright: `/Users/hlamov.ilya/.npm/_npx/9833c18b2d85bc59/node_modules/playwright/index.js` (1.67 alpha, installed for the MCP server)
- Chrome: `/Applications/Google Chrome.app/Contents/MacOS/Google Chrome`
- FFmpeg: `/opt/homebrew/bin/ffmpeg`
- FFprobe: `/opt/homebrew/bin/ffprobe`

The script discovers existing Playwright installations; optional overrides: `PLAYWRIGHT_PACKAGE`, `CHROME_PATH`, `FFMPEG_PATH`, `FFPROBE_PATH`. It does not require the missing Playwright FFmpeg bundle: Chrome CDP emits real JPEG browser frames, encoded by system FFmpeg into H.264 MP4, 25fps, CRF18, faststart.

## Required UI selectors and behavior

Visible navigation controls: `[data-view='spaces']`, `[data-view='assistant']`, `[data-view='monitor']`, `[data-view='load']`, `[data-view='scenarios']`.

| Days | Controls | Expected behavior |
|---|---|---|
| 31, 32 | `#chat-input`, `#chat-submit`, `#confirm-action` | Search first, then explicit booking request; confirmation is visible only after booking submission. |
| 33 | `#chat-input`, `#chat-submit`, `#observe` | Read-only meeting room search; monitor refresh. |
| 34 | `#run-load`, `#observe` | Run actual app load workflow; no hidden team-size input interaction. |
| 35 | `#run-replay`, `#observe` | Run actual app replay scenario with default team size (8); observe resulting state. |

Search prompt: `Найди переговорную на 6 человек завтра в 14:00`. Booking prompt: `Забронируй переговорную на 6 человек завтра в 14:00`. Day 32 uses **15:00** for both prompts to avoid the slot booked on day 31. Days 31–32 submit search, submit explicit booking, then click confirmation. Day 33 searches only at 14:00, without confirming a booking.

Each day uses a fresh browser context, but **backend state persists**. Runs can book meeting rooms through the demo provider, run load checks, and replay scenarios through the actual UI. Confirm the local demo provider is selected in the app before recording; the recorder never switches providers or hides provider labels. This is a room-booking product, not server provisioning.

## Recording semantics

- Continuous real-time capture, not screenshot slides or edited/time-compressed replay.
- Actual browser mouse movement, clicks, typed requests, app progress and backend responses.
- Smooth visible cursor and restrained bottom chapter captions are injected as a pointer-events-none overlay only. No fake product state or intercepted API responses.
- Static browser frames are repeated at their actual elapsed timestamps; animated frames come from the live browser screencast.
- Missing/disabled selectors and failed interactions cause a failed recording rather than skipped/faked steps.
- `<output>.json` contains dependency paths, performed actions with actual timestamps, ffprobe verification, and `recorded`/`failed` status. A failed partial video must not be presented as a completed demo.
- No native Swift app recording is implemented or claimed.

## Verified without launching the app

`node --test scripts/video-tooling.test.mjs`: 5 tests pass (timelines, CLI options, separate room booking slots, no hidden/range team input fill, invalid-input rejection).

`node --check scripts/record-demo.mjs`: passes.

`node scripts/record-demo.mjs --check`: resolves the installed Playwright, Chrome, FFmpeg and FFprobe successfully. Full capture and all required selectors were subsequently verified in the five actual recordings above.
