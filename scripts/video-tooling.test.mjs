import test from 'node:test';
import assert from 'node:assert/strict';
import { parseArgs, buildPlan } from './video-plan.mjs';

test('all five days have ordered real browser interaction plans', () => {
  for (let day = 31; day <= 35; day++) {
    const plan = buildPlan(day);
    assert.ok(plan.length >= 5);
    assert.deepEqual(plan.map(x => x.at), plan.map(x => x.at).sort((a, b) => a - b));
    assert.ok(plan.every(x => x.at < 42 && x.selector));
  }
});
test('CLI supports requested day aliases and output paths', () => {
  assert.equal(parseArgs(['--day35', '--output', 'results/day35/demo.mp4']).day, 35);
  assert.equal(parseArgs(['--day', '32', '--mobile']).mobile, true);
  assert.equal(parseArgs([]).duration, 46);
});
test('meeting room search precedes explicit booking and confirmation', () => {
  for (const day of [31, 32]) {
    const plan = buildPlan(day);
    const time = day === 32 ? '15:00' : '14:00';
    const prompts = plan.filter(x => x.type === 'type').map(x => x.text);
    assert.deepEqual(prompts, [
      `Найди переговорную на 6 человек завтра в ${time}`,
      `Забронируй переговорную на 6 человек завтра в ${time}`,
    ]);
    assert.ok(plan.findIndex(x => x.selector === '#confirm-action') > plan.findLastIndex(x => x.selector === '#chat-submit'));
  }
  assert.ok(!buildPlan(33).some(x => x.selector === '#confirm-action'));
});
test('load and replay do not fill a hidden or range team-size input', () => {
  for (const day of [34, 35]) {
    assert.ok(!buildPlan(day).some(x => x.selector === '#team-size'));
  }
});
test('rejects invalid days, timings, remote targets and missing values', () => {
  for (const args of [
    ['--day', '30'], ['--duration', '61'], ['--duration', 'NaN'],
    ['--url', 'https://example.com'], ['--output'], ['--unknown'],
  ]) assert.throws(() => parseArgs(args));
});
