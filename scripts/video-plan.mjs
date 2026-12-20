export function parseArgs(args) {
  const options = { day: 31, url: 'http://localhost:8131', duration: 46, mobile: false };
  for (let i = 0; i < args.length; i++) {
    const arg = args[i];
    if (/^--day3[1-5]$/.test(arg)) options.day = Number(arg.slice(-2));
    else if (['--day', '--url', '--output', '--duration'].includes(arg)) {
      if (!args[i + 1] || args[i + 1].startsWith('--')) throw new Error(`Missing value: ${arg}`);
      options[arg.slice(2)] = args[++i];
    } else if (['--mobile', '--plan', '--check', '--headed', '--help'].includes(arg)) options[arg.slice(2)] = true;
    else throw new Error(`Unknown option: ${arg}`);
  }
  options.day = Number(options.day);
  options.duration = Number(options.duration);
  if (![31, 32, 33, 34, 35].includes(options.day)) throw new Error('Day must be 31–35');
  if (!Number.isFinite(options.duration) || options.duration < 42 || options.duration > 55) throw new Error('Duration must be 42–55 seconds');
  const url = new URL(options.url);
  if (!['localhost', ['127', '0', '0', '1'].join('.')].includes(url.hostname)) throw new Error('Recording is restricted to the local demo app');
  options.output ??= `results/day${options.day}/demo.mp4`;
  return options;
}

const view = (at, name, caption) => ({ at, type: 'click', selector: `[data-view='${name}']`, caption });
export function buildPlan(day) {
  const bookingTime = day === 32 ? '15:00' : '14:00';
  const assistant = [
    view(5, 'assistant', 'Ассистент · поиск переговорной'),
    { at: 7, type: 'type', selector: '#chat-input', text: `Найди переговорную на 6 человек завтра в ${bookingTime}` },
    { at: 11, type: 'click', selector: '#chat-submit', caption: 'Подбираем переговорную · 6 человек' },
    { at: 17, type: 'type', selector: '#chat-input', text: `Забронируй переговорную на 6 человек завтра в ${bookingTime}` },
    { at: 22, type: 'click', selector: '#chat-submit', caption: 'Бронирование · проверяем детали' },
    { at: 28, type: 'click', selector: '#confirm-action', caption: 'Подтверждаем бронирование переговорной' },
  ];
  switch (day) {
    case 31: return [
      view(1, 'spaces', 'Переговорные · доступные пространства'), ...assistant,
      view(34, 'monitor', 'Наблюдаем выполнение бронирования'),
      { at: 38, type: 'click', selector: '#observe', caption: 'Обновление мониторинга' },
    ];
    case 32: return [
      view(1, 'spaces', 'Переговорные · web'), ...assistant,
      view(34, 'spaces', 'Переговорные · результат бронирования'),
      view(39, 'monitor', 'Мониторинг · web-интерфейс'),
    ];
    case 33: return [
      view(1, 'monitor', 'Мониторинг · текущее состояние'),
      { at: 8, type: 'click', selector: '#observe', caption: 'Получаем наблюдение' },
      view(17, 'assistant', 'Проверяем поиск переговорной'),
      { at: 20, type: 'type', selector: '#chat-input', text: 'Найди переговорную на 6 человек завтра в 14:00' },
      { at: 26, type: 'click', selector: '#chat-submit', caption: 'Переговорные · ответ на основе данных приложения' },
      view(35, 'monitor', 'Возвращаемся к наблюдениям'),
    ];
    case 34: return [
      view(1, 'load', 'Нагрузочная проверка'),
      { at: 13, type: 'click', selector: '#run-load', caption: 'Запуск проверки' },
      view(27, 'monitor', 'Наблюдение после проверки'),
      { at: 31, type: 'click', selector: '#observe', caption: 'Обновляем состояние' },
      view(37, 'load', 'Результаты нагрузочной проверки'),
    ];
    case 35: return [
      view(1, 'scenarios', 'Повторяемые сценарии'),
      { at: 8, type: 'click', selector: '#run-replay', caption: 'Запуск сценария · команда по умолчанию' },
      view(23, 'monitor', 'Проверяем результат'),
      { at: 27, type: 'click', selector: '#observe', caption: 'Наблюдение после сценария' },
      view(34, 'scenarios', 'Итоги выполнения сценария'),
    ];
    default: throw new Error('Unsupported day');
  }
}
