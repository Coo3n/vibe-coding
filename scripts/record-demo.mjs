#!/usr/bin/env node
// Continuous, real-time browser capture. No mocked responses, edited replay, or native-app claims.
import { createRequire } from 'node:module';
import { access, mkdir, readdir, writeFile } from 'node:fs/promises';
import { homedir } from 'node:os';
import path from 'node:path';
import { spawn, spawnSync } from 'node:child_process';
import { once } from 'node:events';
import { setTimeout as sleep } from 'node:timers/promises';
import { parseArgs, buildPlan } from './video-plan.mjs';

const require = createRequire(import.meta.url);
const options = parseArgs(process.argv.slice(2));
if (options.help) {
  console.log('node scripts/record-demo.mjs --day31 [--url http://localhost:8131] [--output results/day31/demo.mp4] [--mobile] [--headed] [--duration 46] [--plan|--check]');
  process.exit(0);
}
const plan = buildPlan(options.day);
if (options.plan) {
  console.log(JSON.stringify({ ...options, plan }, null, 2));
  process.exit(0);
}

async function findPlaywright() {
  const candidates = [process.env.PLAYWRIGHT_PACKAGE, 'playwright', 'playwright-core'];
  const npx = path.join(homedir(), '.npm/_npx');
  for (const dir of await readdir(npx).catch(() => [])) {
    candidates.push(path.join(npx, dir, 'node_modules/playwright'));
  }
  candidates.push(path.join(homedir(), '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'));
  for (const candidate of candidates.filter(Boolean)) {
    try {
      const resolved = require.resolve(candidate);
      const module = require(resolved);
      if (module.chromium) return { chromium: module.chromium, packagePath: resolved };
    } catch { /* Try the next existing package. Never install anything. */ }
  }
  throw new Error('No installed Playwright found. Set PLAYWRIGHT_PACKAGE to its existing package directory.');
}

const { chromium, packagePath } = await findPlaywright();
const chromePath = process.env.CHROME_PATH || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
await access(chromePath);
const ffmpeg = process.env.FFMPEG_PATH || 'ffmpeg';
const ffprobe = process.env.FFPROBE_PATH || 'ffprobe';
for (const binary of [ffmpeg, ffprobe]) {
  const check = spawnSync(binary, ['-version'], { encoding: 'utf8' });
  if (check.status !== 0) throw new Error(`${binary} is unavailable`);
}
const viewport = options.mobile ? { width: 430, height: 900 } : { width: 1440, height: 900 };
const tooling = { packagePath, chromePath, ffmpeg, ffprobe, viewport, capture: 'Continuous real-time CDP screencast → H.264, 25fps; no time edits' };
if (options.check) {
  console.log(JSON.stringify(tooling, null, 2));
  process.exit(0);
}

await mkdir(path.dirname(options.output), { recursive: true });
const browser = await chromium.launch({ executablePath: chromePath, headless: !options.headed });
let encoder;
let encoderDone;
let context;
let cdp;
let started;
let latestFrame;
let stopped = false;
let captureTask;
let error;
let encoderLog = '';
const actions = [];
const report = { day: options.day, url: options.url, ...tooling, mobile: options.mobile, native: false, requestedDuration: options.duration, actions };

// This only decorates the recording; never changes application content, state, or network responses.
async function installOverlay(page) {
  await page.evaluate(({ day, mobile }) => {
    const root = document.createElement('div');
    root.id = 'recording-decoration';
    root.style.cssText = 'position:fixed;inset:0;pointer-events:none;z-index:2147483647;font-family:system-ui,sans-serif';
    const caption = document.createElement('div');
    caption.id = 'recording-caption';
    caption.style.cssText = 'position:absolute;bottom:12px;left:50%;transform:translateX(-50%);max-width:90%;padding:6px 10px;border-radius:4px;background:#20242be6;color:#edf0f4;font-size:12px;white-space:nowrap';
    caption.textContent = `День ${day} · ${mobile ? 'Мобильный web · не native' : 'Запись web-приложения'}`;
    const cursor = document.createElement('div');
    cursor.id = 'recording-cursor';
    cursor.style.cssText = 'position:absolute;top:0;left:0;width:18px;height:18px;border:2px solid white;border-radius:50%;background:#76d3ff44;box-shadow:0 0 0 5px #76d3ff18,0 2px 6px #0007;transform:translate(-50%,-50%);opacity:0';
    root.append(caption, cursor);
    document.documentElement.append(root);
    document.addEventListener('mousemove', e => {
      cursor.style.opacity = '1';
      cursor.style.left = `${e.clientX}px`;
      cursor.style.top = `${e.clientY}px`;
    });
    document.addEventListener('mousedown', () => cursor.animate([
      { scale: '1', boxShadow: '0 0 0 4px #76d3ff44' },
      { scale: '.8', boxShadow: '0 0 0 18px #76d3ff00' },
      { scale: '1' },
    ], { duration: 450 }));
  }, { day: options.day, mobile: options.mobile });
}

try {
  context = await browser.newContext({ viewport, deviceScaleFactor: 1, colorScheme: 'dark', locale: 'ru-RU' });
  const page = await context.newPage();
  page.setDefaultTimeout(4500);
  page.on('pageerror', e => actions.push({ type: 'pageerror', message: e.message }));
  await page.goto(options.url, { waitUntil: 'domcontentloaded', timeout: 20000 });
  await page.locator("[data-view='spaces']").first().waitFor({ state: 'visible' });
  await page.evaluate(() => document.fonts.ready);
  await installOverlay(page);
  cdp = await context.newCDPSession(page);
  cdp.on('Page.screencastFrame', ({ data, sessionId }) => {
    latestFrame = Buffer.from(data, 'base64');
    cdp.send('Page.screencastFrameAck', { sessionId }).catch(() => {});
  });
  await cdp.send('Page.startScreencast', { format: 'jpeg', quality: 92, maxWidth: viewport.width, maxHeight: viewport.height, everyNthFrame: 1 });
  // A real initial screenshot guarantees capture also works on a completely idle page.
  latestFrame = await page.screenshot({ type: 'jpeg', quality: 92 });
  encoder = spawn(ffmpeg, [
    '-hide_banner', '-loglevel', 'warning', '-n', '-f', 'image2pipe', '-framerate', '25',
    '-vcodec', 'mjpeg', '-i', 'pipe:0', '-an', '-c:v', 'libx264', '-preset', 'fast',
    '-crf', '18', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', options.output,
  ], { stdio: ['pipe', 'ignore', 'pipe'] });
  encoder.stderr.on('data', chunk => { encoderLog += chunk.toString(); });
  encoderDone = new Promise((resolve, reject) => {
    encoder.on('error', reject);
    encoder.on('close', code => code === 0 ? resolve() : reject(new Error(`FFmpeg exit ${code}: ${encoderLog}`)));
  });
  // Attach a rejection handler immediately, even while browser actions are running.
  encoderDone.catch(() => {});
  encoder.stdin.on('error', e => { error ??= e; stopped = true; });
  started = performance.now();
  captureTask = (async () => {
    const total = Math.round(options.duration * 25);
    for (let frame = 0; frame < total && !stopped; frame++) {
      const wait = started + frame * 40 - performance.now();
      if (wait > 0) await sleep(wait);
      if (!encoder.stdin.write(latestFrame)) await once(encoder.stdin, 'drain');
    }
    encoder.stdin.end();
  })();
  captureTask.catch(e => { error ??= e; stopped = true; });
  let cursor = { x: viewport.width * .74, y: viewport.height * .6 };
  await page.mouse.move(cursor.x, cursor.y);
  for (const action of plan) {
    const wait = started + action.at * 1000 - performance.now();
    if (wait > 0) await sleep(wait);
    if (error) throw error;
    if (performance.now() - started > (options.duration - 3) * 1000) throw new Error('Interaction exceeded recording timeline');
    if (action.caption) await page.evaluate(({ text, mobile }) => {
      document.querySelector('#recording-caption').textContent = text + (mobile ? ' · мобильный web' : '');
    }, { text: action.caption, mobile: options.mobile });
    const locator = page.locator(action.selector).first();
    await locator.waitFor({ state: 'visible' });
    await locator.scrollIntoViewIfNeeded();
    const box = await locator.boundingBox();
    if (!box) throw new Error(`Not visible: ${action.selector}`);
    const target = { x: box.x + box.width / 2, y: box.y + box.height / 2 };
    for (let step = 1; step <= 28; step++) {
      const progress = step / 28;
      const eased = progress * progress * (3 - 2 * progress);
      await page.mouse.move(cursor.x + (target.x - cursor.x) * eased, cursor.y + (target.y - cursor.y) * eased);
      await sleep(16);
    }
    cursor = target;
    await sleep(200);
    if (action.type === 'click') await locator.click();
    else {
      await locator.click();
      await locator.fill('');
      if (action.type === 'type') await locator.pressSequentially(action.text, { delay: 48 });
      else await locator.fill(action.text);
    }
    actions.push({ ...action, elapsed: Number(((performance.now() - started) / 1000).toFixed(2)), status: 'performed' });
    console.log(`${action.at}s ${action.type} ${action.selector}`);
  }
  await captureTask;
  await encoderDone;
  if (error) throw error;
  const probe = spawnSync(ffprobe, ['-v', 'error', '-show_entries', 'format=duration:stream=width,height,codec_name', '-of', 'json', options.output], { encoding: 'utf8' });
  if (probe.status !== 0) throw new Error(`FFprobe failed: ${probe.stderr}`);
  report.media = JSON.parse(probe.stdout);
  const duration = Number(report.media.format.duration);
  if (duration < 35 || duration > 55.1) throw new Error(`Unexpected encoded duration: ${duration}`);
  report.status = 'recorded';
  console.log(`Recorded ${options.output} (${duration.toFixed(2)}s, ${viewport.width}×${viewport.height})`);
} catch (e) {
  error = e;
  report.status = 'failed';
  report.error = e.message;
  console.error(`Recording failed: ${e.message}`);
  process.exitCode = 1;
} finally {
  stopped = true;
  if (cdp) await cdp.send('Page.stopScreencast').catch(() => {});
  if (encoder && !encoder.stdin.destroyed) encoder.stdin.end();
  if (captureTask) await captureTask.catch(() => {});
  if (encoderDone) await encoderDone.catch(() => {});
  await browser.close();
  await writeFile(`${options.output}.json`, JSON.stringify(report, null, 2) + '\n');
}
