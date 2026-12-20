import { test } from 'node:test';
import assert from 'node:assert/strict';

async function fixture(t, options = {}) {
  const { createServer } = await import('../apps/api/server.mjs');
  const server = createServer(options);
  await new Promise(resolve => server.listen(0, 'localhost', resolve));
  t.after(() => new Promise(resolve => server.close(resolve)));
  const base = `http://localhost:${server.address().port}`;
  const request = async (path, body) => {
    const response = await fetch(base + path, body === undefined ? {} : {
      method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body),
    });
    return { status: response.status, data: await response.json() };
  };
  return { request, base };
}

test('health, rooms and empty truthful metrics', async t => {
  const { request } = await fixture(t);
  assert.equal((await request('/api/health')).data.mode, 'demo');
  const { spaces } = (await request('/api/spaces')).data;
  assert.deepEqual(spaces.map(s => s.name), ['Атлас', 'Тихая', 'Маяк']);
  assert.ok(spaces.every(s => s.capacity > 0 && s.price > 0 && typeof s.available === 'boolean'));
  const metrics = (await request('/api/metrics')).data;
  assert.equal(metrics.totalRequests, 0);
  assert.deepEqual(metrics.traces, []);
});

test('validation rejects missing message, oversized bodies and invalid client', async t => {
  const { request } = await fixture(t);
  assert.equal((await request('/api/chat', {})).status, 400);
  assert.equal((await request('/api/chat', { message: 'hi', client: 'other' })).status, 400);
  assert.equal((await request('/api/chat', { message: 'a'.repeat(70000) })).status, 413);
});

test('clarification, two tools, citations, explicit session-bound single-use confirmation', async t => {
  const { request } = await fixture(t);
  const clarification = (await request('/api/chat', { message: 'Нужна переговорная', sessionId: 'alice' })).data;
  assert.match(clarification.answer, /сколько|человек/i);
  assert.equal(clarification.pendingAction, undefined);
  const chat = (await request('/api/chat', { message: 'Забронируй на 8 человек завтра в 14:00', sessionId: 'alice' })).data;
  assert.equal(chat.mode, 'demo');
  assert.deepEqual(chat.tools.map(t => t.name), ['search_spaces', 'check_availability']);
  assert.ok(chat.tools.every(t => t.status === 'success'));
  assert.ok(chat.sources[0].quote);
  assert.ok(chat.pendingAction.id);
  assert.equal((await request('/api/bookings')).data.bookings.length, 0);
  assert.equal((await request('/api/confirm', { actionId: chat.pendingAction.id, sessionId: 'bob' })).status, 403);
  const confirmed = await request('/api/confirm', { actionId: chat.pendingAction.id, sessionId: 'alice' });
  assert.equal(confirmed.status, 200);
  assert.equal(confirmed.data.booking.spaceId, chat.pendingAction.spaceId);
  assert.equal((await request('/api/confirm', { actionId: chat.pendingAction.id, sessionId: 'alice' })).status, 409);
  assert.equal((await request('/api/bookings')).data.bookings.length, 1);
});

test('failure injection is explicit, never produces pending booking; metrics and observe derive from records', async t => {
  const { request } = await fixture(t, { allowDemoFailures: true });
  const failed = await request('/api/chat', { message: 'На 8 человек завтра в 14:00', demoFailure: 'availability' });
  assert.equal(failed.status, 200);
  assert.equal(failed.data.pendingAction, undefined);
  assert.equal(failed.data.tools.at(-1).status, 'error');
  const metrics = (await request('/api/metrics')).data;
  assert.equal(metrics.totalRequests, 1);
  assert.equal(metrics.errors, 1);
  assert.equal(metrics.toolCalls, 2);
  assert.ok(metrics.traces[0].durationMs >= 0);
  assert.equal((await request('/api/observe', {})).data.metrics.totalRequests, 1);
});

test('cache, daily budget, bounded synthetic load test and read-only replay', async t => {
  const { request } = await fixture(t, { dailyBudget: 3 });
  const body = { message: 'На 4 человека завтра в 14:00', sessionId: 'cache' };
  await request('/api/chat', body);
  await request('/api/chat', body);
  assert.equal((await request('/api/metrics')).data.cacheHits, 1);
  await request('/api/chat', body);
  assert.equal((await request('/api/chat', body)).status, 429);
  const load = (await request('/api/loadtest', { count: 6 })).data;
  assert.equal(load.mode, 'demo');
  assert.equal(load.model, 'synthetic-demo');
  assert.equal(load.before.requests, 6);
  assert.equal(load.after.requests, 6);
  assert.ok(load.after.providerCalls < load.before.providerCalls);
  assert.equal((await request('/api/loadtest', { count: 101 })).status, 400);
  const replay = (await request('/api/replay', {})).data;
  assert.deepEqual(replay.comparisons.map(c => c.teamSize), [4, 8, 12]);
  assert.equal((await request('/api/bookings')).data.bookings.length, 0);
});

test('retry and bounded queue handle provider requests without external network', async t => {
  let calls = 0;
  const provider = { mode: 'demo', async generate() {
    calls++;
    if (calls === 1) { const error = new Error('Temporary'); error.retryable = true; throw error; }
    return { answer: 'Ответ провайдера', usage: { inputTokens: 2, outputTokens: 3, costUsd: 0 } };
  } };
  const { request } = await fixture(t, { provider });
  const result = await request('/api/chat', { message: 'Привет' });
  assert.equal(result.status, 200);
  const metrics = (await request('/api/metrics')).data;
  assert.equal(metrics.retries, 1);
  assert.equal(metrics.usage.inputTokens, 2);
});

test('client module and static assets have browser-safe MIME and traversal is not served', async t => {
  const { base } = await fixture(t);
  const response = await fetch(base + '/packages/client/api.js');
  assert.equal(response.status, 200);
  assert.match(response.headers.get('content-type'), /javascript/);
  assert.match(await response.text(), /export/);
  const bad = await fetch(base + '/.git/config');
  assert.equal(bad.status, 404);
  const moduleResponse = await fetch(base + '/render.mjs');
  assert.equal(moduleResponse.status, 200);
  assert.match(moduleResponse.headers.get('content-type'), /javascript/);
});

test('shared browser request accepts fetch-style options and surfaces readable errors', async t => {
  const { base } = await fixture(t);
  const { request } = await import('../packages/client/api.js');
  const response = await request(base + '/api/chat', { method: 'POST', body: { message: 'Забронируй на 8 человек завтра в 14:00', sessionId: 'client' } });
  assert.equal(response.pendingAction.spaceId, 'atlas');
  await assert.rejects(request(base + '/api/chat', { method: 'POST', body: {} }), /message обязателен/);
});

test('named room preference is respected, confirmation prose never writes a booking', async t => {
  const { request } = await fixture(t);
  const response = await request('/api/chat', { message: 'Забронируй Маяк на 4 человека завтра в 14:00', sessionId: 'preference' });
  assert.equal(response.data.pendingAction.spaceId, 'mayak');
  await request('/api/chat', { message: 'Да, подтверждаю', sessionId: 'preference' });
  assert.deepEqual((await request('/api/bookings')).data.bookings, []);
});

test('disabled demo flags are rejected and failed provider exhausts only one retry', async t => {
  const { request } = await fixture(t);
  assert.equal((await request('/api/chat', { message: 'Привет', demoFailure: 'availability' })).status, 400);
  const failing = await fixture(t, { provider: { mode: 'demo', async generate() {
    const error = new Error('Temporary'); error.retryable = true; throw error;
  } } });
  assert.equal((await failing.request('/api/chat', { message: 'Привет' })).status, 503);
  const metrics = (await failing.request('/api/metrics')).data;
  assert.equal(metrics.providerCalls, 2);
  assert.equal(metrics.retries, 1);
  assert.equal(metrics.errors, 1);
});

test('queue rejects excess concurrent requests without hanging accepted work', async t => {
  let release, started;
  const ready = new Promise(resolve => { started = resolve; });
  const gate = new Promise(resolve => { release = resolve; });
  const { request } = await fixture(t, {
    concurrency: 1, queueLimit: 0,
    provider: { mode: 'demo', async generate({ answer }) { started(); await gate; return { answer, usage: { inputTokens: 0, outputTokens: 0, costUsd: 0 } }; } },
  });
  const first = request('/api/chat', { message: 'Первый', sessionId: 'first' });
  await ready;
  const second = await request('/api/chat', { message: 'Второй', sessionId: 'second' });
  release();
  assert.equal(second.status, 429);
  assert.equal(second.data.code, 'QUEUE_FULL');
  assert.equal((await first).status, 200);
});

test('cancellation knowledge is retrieved with literal demo policy citation, without team clarification', async t => {
  const { request } = await fixture(t);
  const result = (await request('/api/chat', { message: 'Какие правила отмены бронирования?' })).data;
  assert.match(result.answer, /2 часа/);
  assert.match(result.answer, /демо/i);
  assert.ok(result.sources.some(source => source.quote.includes('2 часа') && result.answer.includes(source.quote)));
  assert.equal(result.pendingAction, undefined);
  assert.deepEqual(result.tools, []);
});

test('replay lists every adequate room for selected team and validates bounds without writes', async t => {
  const { request } = await fixture(t);
  const result = (await request('/api/replay', { teamSize: 4 })).data;
  assert.deepEqual(result.options.map(option => option.spaceId), ['quiet', 'atlas', 'mayak']);
  assert.ok(result.options.every(option => option.capacity >= 4 && option.price > 0 && option.reason));
  assert.deepEqual(result.comparisons.map(option => option.teamSize), [4, 8, 12]);
  assert.equal((await request('/api/replay', { teamSize: 14 })).data.options.length, 0);
  for (const teamSize of [1, 15, 2.5, '8']) assert.equal((await request('/api/replay', { teamSize })).status, 400);
  assert.deepEqual((await request('/api/bookings')).data.bookings, []);
});

test('search offers a recommendation without confirmation token, trace has bounded demo message', async t => {
  const { request } = await fixture(t);
  const message = 'Найди комнату на 8 человек завтра в 14:00 ' + 'важно '.repeat(30);
  const result = (await request('/api/chat', { message })).data;
  assert.equal(result.pendingAction, undefined);
  assert.match(result.answer, /Атлас/);
  assert.doesNotMatch(result.answer, /Подтвердите/);
  const trace = (await request('/api/metrics')).data.traces[0];
  assert.equal(trace.message, message.slice(0, 100));
  assert.equal(trace.model, 'synthetic-demo');
  assert.ok(trace.durationMs >= 180, 'demo loading includes explicitly simulated 200ms delay');
});
