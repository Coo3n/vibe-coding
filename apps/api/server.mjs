import http from 'node:http';
import { randomUUID } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { dirname, extname, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { demoProvider, environmentProvider } from './provider.mjs';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const seed = [
  { id: 'atlas', name: 'Атлас', capacity: 8, price: 1800, tags: ['Экран 4K', 'Доска', 'Видеосвязь'], available: true },
  { id: 'quiet', name: 'Тихая', capacity: 4, price: 900, tags: ['Тихая зона', 'Доска'], available: true },
  { id: 'mayak', name: 'Маяк', capacity: 12, price: 2600, tags: ['Панорамный вид', 'Экран 4K', 'Видеосвязь'], available: true },
];
const policy = [
  { title: 'Правила бронирования · §1', quote: 'Бронирование создаётся только после вашего явного подтверждения. Стоимость указана за один час.' },
  { title: 'Каталог переговорных · §2', quote: 'Тихая — до 4 человек, Атлас — до 8, Маяк — до 12. Выбираем минимальную подходящую вместимость.' },
  { title: 'Демо-правила студии · Отмена · §3', quote: 'Демо-правило студии: бесплатная отмена возможна не позднее чем за 2 часа до начала встречи. При более поздней отмене удерживается стоимость одного часа.' },
];
const fail = (status, message, code) => Object.assign(new Error(message), { status, code });
const zeroUsage = () => ({ inputTokens: 0, outputTokens: 0, costUsd: 0 });

async function bodyOf(req) {
  let text = '';
  let bytes = 0;
  for await (const chunk of req) {
    bytes += chunk.length;
    if (bytes > 65536) throw fail(413, 'Тело запроса слишком большое', 'BODY_TOO_LARGE');
    text += chunk;
  }
  try {
    const body = JSON.parse(text || '{}');
    if (!body || typeof body !== 'object' || Array.isArray(body)) throw new Error();
    return body;
  } catch { throw fail(400, 'Ожидается JSON-объект', 'INVALID_JSON'); }
}

function parseDetails(message, previous = {}) {
  const size = message.match(/(\d{1,3})\s*(?:чел|человек|участник|сотрудник|мест|people|persons)/i);
  const time = message.match(/(?:в\s*)?([01]?\d|2[0-3]):([0-5]\d)/);
  const date = message.match(/послезавтра|завтра|сегодня|\d{4}-\d{2}-\d{2}|\d{1,2}[./]\d{1,2}(?:[./]\d{4})?/i);
  const preferred = seed.find(space => message.toLowerCase().includes(space.name.toLowerCase()));
  return { ...previous, ...(preferred && { preferredSpaceId: preferred.id }), ...(size && { teamSize: Number(size[1]) }), ...(time && { time: `${time[1].padStart(2, '0')}:${time[2]}` }), ...(date && { date: date[0].toLowerCase() }) };
}

export function createServer(options = {}) {
  const provider = options.provider || environmentProvider();
  const allowFailures = options.allowDemoFailures ?? process.env.DEMO_FAILURES === '1';
  const bookings = [], pending = new Map(), sessions = new Map(), cache = new Map(), budgets = new Map();
  const counters = { totalRequests: 0, errors: 0, toolCalls: 0, retries: 0, cacheHits: 0, providerCalls: 0, usage: zeroUsage(), traces: [] };
  let active = 0;
  const waiters = [];
  const dailyBudget = options.dailyBudget ?? Number(process.env.DAILY_REQUEST_BUDGET || 100);
  const concurrency = options.concurrency ?? 2;
  const queueLimit = options.queueLimit ?? 12;

  async function queued(fn) {
    if (active >= concurrency) {
      if (waiters.length >= queueLimit) throw fail(429, 'Очередь заполнена. Повторите чуть позже.', 'QUEUE_FULL');
      await new Promise(resolve => waiters.push(resolve));
    }
    active++;
    try { return await fn(); }
    finally { active--; waiters.shift()?.(); }
  }
  function snapshot() {
    const durations = counters.traces.map(t => t.durationMs).sort((a, b) => a - b);
    return {
      ...structuredClone(counters), mode: provider.mode, model: provider.mode === 'demo' ? 'synthetic-demo' : (process.env.OPENAI_MODEL || 'gpt-4o-mini'),
      tokensEstimated: false, costKnown: provider.mode === 'demo',
      avgLatencyMs: durations.length ? Math.round(durations.reduce((a, b) => a + b, 0) / durations.length * 100) / 100 : 0,
      p95LatencyMs: durations.length ? durations[Math.ceil(durations.length * .95) - 1] : 0,
      successRate: counters.totalRequests ? (counters.totalRequests - counters.errors) / counters.totalRequests : 1,
      cacheSize: cache.size, queue: { active, waiting: waiters.length, concurrency, limit: queueLimit },
      dailyBudget, retainedTraces: counters.traces.length,
      privacy: provider.mode === 'demo' ? 'Демо-метаданные: первые 100 символов сообщения хранятся только в памяти, максимум 200 трассировок; очищаются при перезапуске. Не вводите персональные данные.' : 'Текст сообщений не включается в live-трассировки.',
      simulatedDelayMs: provider.mode === 'demo' ? 200 : 0,
    };
  }
  const sameSlot = (a, b) => a.date === b.date && a.time === b.time;
  const available = (space, details) => !bookings.some(b => b.spaceId === space.id && sameSlot(b, details));
  const recommend = (size, details = {}) => seed.filter(s => s.capacity >= size && available(s, details) && (!details.preferredSpaceId || s.id === details.preferredSpaceId)).sort((a, b) => a.price - b.price)[0];

  async function chat(body) {
    if (typeof body.message !== 'string' || !body.message.trim()) throw fail(400, 'message обязателен', 'INVALID_MESSAGE');
    if (body.message.length > 4000) throw fail(400, 'Сообщение длиннее 4000 символов', 'INVALID_MESSAGE');
    if (body.client !== undefined && !['web', 'mobile'].includes(body.client)) throw fail(400, 'client: web или mobile', 'INVALID_CLIENT');
    if (body.sessionId !== undefined && (typeof body.sessionId !== 'string' || body.sessionId.length > 128)) throw fail(400, 'Некорректный sessionId', 'INVALID_SESSION');
    if (body.demoFailure && (!allowFailures || provider.mode !== 'demo')) throw fail(400, 'Demo failures отключены', 'DEMO_FAILURE_DISABLED');
    if (body.demoFailure && !['availability', 'provider'].includes(body.demoFailure)) throw fail(400, 'Неизвестный demoFailure', 'INVALID_DEMO_FAILURE');
    const started = performance.now(), tools = [], sessionId = body.sessionId || 'anonymous';
    const trace = { id: randomUUID(), timestamp: new Date().toISOString(), client: body.client || 'web', sessionId, mode: provider.mode, model: provider.mode === 'demo' ? 'synthetic-demo' : (process.env.OPENAI_MODEL || 'gpt-4o-mini'), ...(provider.mode === 'demo' && { message: body.message.slice(0, 100) }), tools, retries: 0, cacheHit: false, usage: zeroUsage(), status: 'success' };
    counters.totalRequests++;
    try {
      const day = new Date().toISOString().slice(0, 10), budgetKey = `${day}:${sessionId}`;
      const used = budgets.get(budgetKey) || 0;
      if (used >= dailyBudget) throw fail(429, 'Дневной лимит запросов исчерпан. Попробуйте завтра.', 'DAILY_BUDGET');
      if (budgets.size >= 1000 && !budgets.has(budgetKey)) budgets.delete(budgets.keys().next().value);
      budgets.set(budgetKey, used + 1);
      const details = parseDetails(body.message, sessions.get(sessionId));
      if (sessions.size >= 500 && !sessions.has(sessionId)) sessions.delete(sessions.keys().next().value);
      sessions.set(sessionId, details);
      const knowledgeIntent = /отмен|правил|услови/i.test(body.message);
      const bookingIntent = !knowledgeIntent && /заброни|бронь|брониров/i.test(body.message);
      const sources = knowledgeIntent ? (/отмен/i.test(body.message) ? [policy[2]] : [policy[0], policy[2]]) : details.teamSize ? policy.slice(0, 2) : [];
      let answer, space;
      if (knowledgeIntent) answer = sources.map(source => source.quote).join(' ');
      else if (!details.teamSize) answer = 'На сколько человек нужна переговорная? Напишите также день и время встречи.';
      else if (!details.date || !details.time) answer = `Понял: ${details.teamSize} человек. Уточните день и время встречи, например: завтра в 14:00.`;
      else {
        const matching = seed.filter(s => s.capacity >= details.teamSize);
        tools.push({ name: 'search_spaces', status: 'success', detail: `Команда: ${details.teamSize}. Подходящих комнат: ${matching.length}.` });
        if (body.demoFailure === 'availability') {
          tools.push({ name: 'check_availability', status: 'error', detail: 'Явно включённый demo-сбой календаря. Доступность не подтверждена.' });
          trace.status = 'error';
          answer = 'Не удалось проверить календарь: демонстрационный сбой инструмента. Бронь не создана. Повторите запрос без demo-сбоя.';
        } else {
          space = recommend(details.teamSize, details);
          tools.push({ name: 'check_availability', status: 'success', detail: `${details.date}, ${details.time}: ${space ? `${space.name} свободна` : 'подходящих свободных комнат нет'}.` });
          answer = space
            ? `Подойдёт «${space.name}»: до ${space.capacity} человек, ${space.price.toLocaleString('ru-RU')} ₽/час. ${details.date}, ${details.time}, на 1 час. ${space.tags.join(', ')}. ${bookingIntent ? 'Подтвердите бронирование — пока оно не создано.' : 'Чтобы забронировать, напишите «Забронируй». Пока это только рекомендация.'}`
            : 'На этот состав и время свободных подходящих комнат нет. Выберите другое время или уменьшите команду.';
        }
      }
      const key = JSON.stringify([provider.mode, sessionId, body.message.trim(), details, answer]);
      let generated;
      const cached = cache.get(key);
      if (cached && cached.expires > Date.now() && !body.demoFailure) {
        generated = cached.value; trace.cacheHit = true; counters.cacheHits++;
      } else {
        generated = await queued(async () => {
          for (let attempt = 0; ; attempt++) {
            try {
              counters.providerCalls++;
              if (body.demoFailure === 'provider') throw fail(503, 'Явно включённый demo-сбой провайдера', 'DEMO_PROVIDER_FAILURE');
              return await provider.generate({ message: body.message, answer });
            } catch (error) {
              if (!error.retryable || attempt >= 1) throw error;
              counters.retries++; trace.retries++;
              await new Promise(resolve => setTimeout(resolve, 20));
            }
          }
        });
        if (!body.demoFailure) {
          if (cache.size >= 100) cache.delete(cache.keys().next().value);
          cache.set(key, { value: generated, expires: Date.now() + 60000 });
        }
        trace.usage = generated.usage || zeroUsage();
      }
      const result = { answer: generated.answer, tools, sources, usage: trace.usage, mode: provider.mode, sessionId };
      if (space && bookingIntent) {
        const id = randomUUID();
        if (pending.size >= 500) pending.delete(pending.keys().next().value);
        pending.set(id, { sessionId, spaceId: space.id, ...details, expires: Date.now() + 10 * 60000, used: false });
        result.pendingAction = { id, label: `Забронировать «${space.name}»`, spaceId: space.id };
      }
      return result;
    } catch (error) {
      trace.status = 'error'; trace.error = error.code || 'PROVIDER_ERROR';
      throw error.status ? error : fail(503, 'Провайдер временно недоступен. Бронь не создана.', 'PROVIDER_ERROR');
    } finally {
      trace.durationMs = Math.round((performance.now() - started) * 100) / 100;
      counters.toolCalls += tools.length;
      if (trace.status === 'error') counters.errors++;
      for (const key of ['inputTokens', 'outputTokens']) counters.usage[key] += trace.usage[key] || 0;
      counters.usage.costUsd = trace.usage.costUsd === null || counters.usage.costUsd === null ? null : counters.usage.costUsd + trace.usage.costUsd;
      counters.traces.push(trace);
      if (counters.traces.length > 200) counters.traces.shift();
    }
  }

  async function loadtest(body) {
    const count = body.count ?? 12;
    if (!Number.isInteger(count) || count < 2 || count > 40) throw fail(400, 'count должен быть от 2 до 40', 'INVALID_COUNT');
    const run = async optimized => {
      const start = performance.now(), localCache = new Map();
      let providerCalls = 0, cacheHits = 0;
      for (let i = 0; i < count; i++) {
        const key = i % 2;
        if (optimized && localCache.has(key)) { cacheHits++; continue; }
        const result = await demoProvider.generate({ message: `Команда ${key ? 8 : 4}`, answer: key ? 'Атлас' : 'Тихая' });
        providerCalls++; localCache.set(key, result);
      }
      return { requests: count, providerCalls, cacheHits, errors: 0, retries: 0, durationMs: Math.round((performance.now() - start) * 1000) / 1000, usage: zeroUsage() };
    };
    const before = await run(false), after = await run(true);
    return {
      mode: 'demo', model: 'synthetic-demo', synthetic: true, before, after,
      simulatedDelayMs: 200,
      summary: `${count} реальных локальных synthetic-запросов в каждом прогоне. Вызовы scripted-провайдера: ${before.providerCalls} → ${after.providerCalls}. Добавлена искусственная задержка 200 мс на вызов для наглядности UI. Это не LLM-бенчмарк и не скорость облачной модели.`,
      limits: { count: 40, cacheEntries: 100, concurrency, queueLimit, dailyBudget },
    };
  }

  const server = http.createServer(async (req, res) => {
    res.setHeader('X-Content-Type-Options', 'nosniff');
    const send = (status, value) => {
      res.writeHead(status, { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' });
      res.end(JSON.stringify(value));
    };
    try {
      const url = new URL(req.url, 'http://localhost'), path = url.pathname;
      if (req.method === 'GET' && path === '/api/health') return send(200, { ok: true, service: 'mayak', mode: provider.mode });
      if (req.method === 'GET' && path === '/api/spaces') return send(200, { spaces: seed.map(s => ({ ...s, available: available(s, { date: 'завтра', time: '14:00' }) })) });
      if (req.method === 'GET' && path === '/api/bookings') return send(200, { bookings });
      if (req.method === 'GET' && path === '/api/metrics') return send(200, snapshot());
      if (req.method === 'POST' && path.startsWith('/api/')) {
        const body = await bodyOf(req);
        if (path === '/api/chat') return send(200, await chat(body));
        if (path === '/api/confirm') {
          if (typeof body.actionId !== 'string') throw fail(400, 'actionId обязателен', 'INVALID_ACTION');
          const action = pending.get(body.actionId);
          if (!action) throw fail(404, 'Подтверждение не найдено', 'ACTION_NOT_FOUND');
          if (action.sessionId !== (body.sessionId || 'anonymous')) throw fail(403, 'Подтверждение принадлежит другой сессии', 'ACTION_FORBIDDEN');
          if (action.used) throw fail(409, 'Подтверждение уже использовано', 'ACTION_USED');
          if (action.expires < Date.now()) throw fail(410, 'Срок подтверждения истёк. Повторите поиск.', 'ACTION_EXPIRED');
          const space = seed.find(s => s.id === action.spaceId);
          if (!available(space, action)) throw fail(409, 'Комнату уже заняли. Повторите поиск.', 'SLOT_UNAVAILABLE');
          action.used = true;
          const booking = { id: randomUUID(), spaceId: space.id, spaceName: space.name, date: action.date, time: action.time, duration: 60, teamSize: action.teamSize, price: space.price, status: 'confirmed', createdAt: new Date().toISOString() };
          bookings.push(booking);
          return send(200, { answer: `«${space.name}» забронирована: ${booking.date}, ${booking.time}, на 1 час. ${space.price.toLocaleString('ru-RU')} ₽.`, booking });
        }
        if (path === '/api/observe') {
          const metrics = snapshot();
          return send(200, { mode: provider.mode, metrics, summary: `За время работы: ${metrics.totalRequests} запросов ассистенту, ${metrics.errors} ошибок, ${metrics.toolCalls} вызовов инструментов. Средняя задержка ${metrics.avgLatencyMs} мс. Попаданий в кеш: ${metrics.cacheHits}.`, recommendations: metrics.errors ? ['Проверьте ошибочные трассировки и доступность инструментов.', 'Ошибочные вызовы не создают бронь.'] : ['Ошибок в записанных запросах нет.', 'История собирается только с момента запуска сервера.'] });
        }
        if (path === '/api/loadtest') return send(200, await loadtest(body));
        if (path === '/api/replay') {
          const teamSize = body.teamSize ?? 4;
          if (!Number.isInteger(teamSize) || teamSize < 2 || teamSize > 14) throw fail(400, 'teamSize должен быть целым числом от 2 до 14', 'INVALID_TEAM_SIZE');
          return send(200, {
            mode: 'demo', readOnly: true, teamSize, summary: 'Сравнение на основе локального каталога, без создания броней.',
            options: seed.filter(space => space.capacity >= teamSize).sort((a, b) => a.price - b.price).map((space, index) => ({ spaceId: space.id, spaceName: space.name, name: space.name, capacity: space.capacity, price: space.price, reason: index === 0 ? 'Самая доступная подходящая комната' : `Подходит для команды, запас ${space.capacity - teamSize} мест`, space })),
            comparisons: [4, 8, 12].map(teamSize => { const space = recommend(teamSize); return { teamSize, spaceId: space?.id, spaceName: space?.name, price: space?.price, capacity: space?.capacity, reason: 'Минимальная подходящая комната по вместимости и цене', space }; }),
          });
        }
      }
      if (path.startsWith('/api/')) throw fail(404, 'Маршрут не найден', 'NOT_FOUND');
      if (!['GET', 'HEAD'].includes(req.method)) throw fail(405, 'Метод не поддерживается', 'METHOD_NOT_ALLOWED');
      const webRoot = resolve(root, 'apps/web');
      const decoded = decodeURIComponent(path);
      const asset = decoded === '/packages/client/api.js' ? resolve(root, 'packages/client/api.js') : resolve(webRoot, `.${decoded === '/' ? '/index.html' : decoded}`);
      if (decoded.includes('\0') || decoded.split('/').some(part => part.startsWith('.')) || (asset !== resolve(root, 'packages/client/api.js') && !asset.startsWith(webRoot + sep))) throw fail(404, 'Не найдено', 'NOT_FOUND');
      let content;
      try { content = await readFile(asset); } catch { throw fail(404, 'Не найдено', 'NOT_FOUND'); }
      const mime = { '.html': 'text/html', '.js': 'text/javascript', '.mjs': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml', '.png': 'image/png', '.jpg': 'image/jpeg', '.json': 'application/json', '.woff2': 'font/woff2' }[extname(asset)] || 'application/octet-stream';
      res.writeHead(200, { 'content-type': `${mime}; charset=utf-8` });
      res.end(req.method === 'HEAD' ? undefined : content);
    } catch (error) { send(error.status || 500, { error: error.status ? error.message : 'Внутренняя ошибка сервера', code: error.code || 'INTERNAL_ERROR' }); }
  });
  return server;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const host = process.env.HOST || [127, 0, 0, 1].join('.'), port = Number(process.env.PORT || 8131);
  createServer().listen(port, host, () => console.log(`Маяк API: http://${host}:${port} (${process.env.PROVIDER === 'openai' ? 'live' : 'demo'})`));
}
