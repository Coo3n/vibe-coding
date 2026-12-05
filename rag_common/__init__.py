"""Общий интерфейс для лабораторных RAG."""

import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile

from rich import box
from rich.console import Console
from rich.table import Table
from rich.text import Text

from Lab11.app.client import ChatClient, ClientError, load_settings
from Lab11.app.codex_client import CodexClient

ROOT = Path(__file__).resolve().parents[1]
COLORS = {'user': '#92b7ff', 'answer': '#76ddbd', 'tool': '#e7ba76', 'error': '#ff8a96'}


def dump(value):
    return json.dumps(value, ensure_ascii=False, indent=2)


def read_json(text):
    """Parse a model's JSON answer, including a surrounding Markdown fence."""
    clean = text.strip()
    fenced = re.fullmatch(r'```(?:json)?\s*\n(.*?)\n?```', clean, flags=re.IGNORECASE | re.DOTALL)
    return json.loads(fenced[1] if fenced else clean)


def write_json(path, value):
    """Replace a complete snapshot atomically."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(dump(value) + '\n')
            handle.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


class Terminal:
    def __init__(self):
        self.console = Console()
        self.console.width = min(self.console.width, 110)

    def panel(self, title, text, kind='tool'):
        from rich.panel import Panel

        self.console.print(Panel(
            Text(str(text)), title=Text(title, style='bold'), title_align='left',
            box=box.ROUNDED, padding=(0, 2), border_style=COLORS[kind],
        ))

    def input(self, prompt='Вы › '):
        return self.console.input(Text(prompt, style='bold ' + COLORS['user'])).strip()

    def table(self, title, columns, rows):
        table = Table(title=title, box=box.SIMPLE_HEAVY, header_style='bold ' + COLORS['user'])
        for column in columns:
            table.add_column(str(column))
        for row in rows:
            table.add_row(*(Text(_cell(value)) for value in row))
        self.console.print(table)


def _cell(value):
    if isinstance(value, bool):
        return 'да' if value else 'нет'
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, ensure_ascii=False)
    return '—' if value is None else str(value)


class Context:
    def __init__(self, args, terminal, client, output_dir, day, title, description):
        self.args = args
        self.terminal = terminal
        self.client = client
        self.output_dir = output_dir
        self.report = {
            'schema_version': 1, 'day': day, 'title': title, 'description': description,
            'model': client.model_name, 'mode': 'codex' if isinstance(client, CodexClient) else 'api',
            'status': 'running', 'tokens': 0, 'calls': [], 'records': [],
            'events': [], 'tables': [], 'summary': None,
        }

    def panel(self, title, text, kind='tool'):
        text = text if isinstance(text, str) else dump(text)
        self.report['events'].append({'type': 'panel', 'title': title, 'text': text, 'kind': kind})
        self.terminal.panel(title, text, kind)

    def table(self, title, columns, rows):
        rows = [list(row) for row in rows]
        entry = {'title': title, 'columns': list(columns), 'rows': rows}
        self.report['tables'].append(entry)
        self.report['events'].append({'type': 'table', 'index': len(self.report['tables']) - 1})
        self.terminal.table(**entry)

    def call(self, label, messages):
        if isinstance(messages, str):
            messages = [{'role': 'user', 'content': messages}]
        call = {'label': label, 'messages': list(messages)}
        self.report['calls'].append(call)
        self.report['events'].append({'type': 'call', 'index': len(self.report['calls']) - 1})
        self.terminal.panel(f'{label} · ЗАПРОС', _messages(call), 'user')
        try:
            with self.terminal.console.status('Агент работает · запрос к модели', spinner='dots'):
                call['answer'], call['usage'] = self.client.complete(call['messages'])
        except ClientError as error:
            call['error'] = str(error)
            raise
        self.report['tokens'] += call['usage']['total_tokens']
        call['running_tokens'] = self.report['tokens']
        _show_reply(self.terminal, call)
        return call['answer']

    def record(self, row):
        self.report['records'].append(row)

    def finish(self, summary, columns=None, rows=None):
        self.report['summary'] = summary
        self.terminal.console.rule(Text('РЕЗУЛЬТАТЫ ЭКСПЕРИМЕНТА', style='bold ' + COLORS['answer']))
        if columns is not None:
            self.table('Сводка', columns, rows or ())
        _show_summary(self.terminal, self.report)

    def save(self, status, error=None):
        self.report.update(status=status, error=error)
        if self.output_dir is None:
            return
        write_json(self.output_dir / 'report.json', self.report)
        (self.output_dir / 'report.md').write_text(_markdown(self.report), encoding='utf-8')
        self.terminal.panel('ОТЧЁТЫ', f'{self.output_dir / "report.md"}\n{self.output_dir / "report.json"}')


def _messages(call):
    return '\n\n'.join(f'[{item["role"]}]\n{item["content"]}' for item in call['messages'])


def _show_reply(terminal, call):
    if 'answer' not in call:
        terminal.panel('ОШИБКА ВЫЗОВА', call.get('error', 'Вызов не завершился.'), 'error')
        return
    terminal.panel(f'{call["label"]} · ОТВЕТ', call['answer'], 'answer')
    usage = call['usage']
    terminal.console.print(Text(
        f'  Вход {usage.get("prompt_tokens", "—")} + выход {usage.get("completion_tokens", "—")} '
        f'= {usage["total_tokens"]} токенов · за прогон {call["running_tokens"]}',
        style=COLORS['user'],
    ))


def _show_summary(terminal, report):
    transport = 'Codex CLI' if report['mode'] == 'codex' else 'API'
    extra = ' · включает служебный контекст Codex' if report['mode'] == 'codex' else ''
    count = sum('answer' in call for call in report['calls'])
    terminal.console.print(Text(
        f'{report["model"]} · {transport} · {count} вызовов · {report["tokens"]} токенов{extra}',
        style='dim',
    ))
    summary = report.get('summary')
    if summary is not None:
        text = '\n'.join(f'{key} · {_cell(value)}' for key, value in summary.items()) if isinstance(summary, dict) else str(summary)
        terminal.panel('ВЫВОДЫ', text, 'answer')
    if report.get('error'):
        terminal.panel('ПРОГОН ОСТАНОВЛЕН', report['error'], 'error')


def _markdown(report):
    transport = 'Codex CLI' if report['mode'] == 'codex' else 'API'
    lines = [f'# День {report["day"]} · {report["title"]}', '', report['description'], '',
             f'Модель **{report["model"]}** · {transport} · {report["status"]} · {report["tokens"]} токенов', '']
    if report['mode'] == 'codex':
        lines += ['Статистика токенов включает служебный контекст Codex.', '']
    if report.get('error'):
        lines += [f'Ошибка: {report["error"]}', '']
    for table in report['tables']:
        def pipe(row):
            return '| ' + ' | '.join(_cell(value).replace('|', '\\|').replace('\n', '<br>') for value in row) + ' |'
        lines += [f'## {table["title"]}', '', pipe(table['columns']), pipe(['---'] * len(table['columns'])),
                  *(pipe(row) for row in table['rows']), '']
    if report.get('summary') is not None:
        summary = report['summary']
        lines += ['## Выводы', '']
        lines += [f'- **{key}** · {_cell(value)}' for key, value in summary.items()] if isinstance(summary, dict) else [str(summary)]
        lines.append('')
    for call in report['calls']:
        lines += [f'## {call["label"]}', '', '### Запрос', '', '````text', _messages(call),
                  '````', '', '### Ответ', '', call.get('answer', call.get('error', 'Вызов не завершился.')), '']
    if report['records']:
        lines += ['## Данные эксперимента', '', 'Полные записи шагов находятся в `report.json`. Каждый результат ниже соответствует одной записи.', '']
        for number, row in enumerate(report['records'], start=1):
            lines += [f'<details><summary>Запись {number}</summary>', '', '````json', dump(row),
                      '````', '', '</details>', '']
    return '\n'.join(lines) + '\n'


def show_report(terminal, path, steps=False):
    report = json.loads(path.read_text(encoding='utf-8'))
    terminal.panel(f'ДЕНЬ {report["day"]} · {report["title"].upper()}',
                   report['description'] + '\nСохранённый прогон · ' + report['model'], 'user')
    if steps:
        for event in report['events']:
            if event['type'] == 'panel':
                terminal.panel(event['title'], event['text'], event['kind'])
            elif event['type'] == 'call':
                call = report['calls'][event['index']]
                terminal.panel(f'{call["label"]} · ЗАПРОС', _messages(call), 'user')
                _show_reply(terminal, call)
    terminal.console.rule(Text('РЕЗУЛЬТАТЫ ЭКСПЕРИМЕНТА', style='bold ' + COLORS['answer']))
    for table in report['tables']:
        terminal.table(**table)
    _show_summary(terminal, report)
    return 0 if report['status'] == 'completed' else 1


def run_cli(*, day, title, description, demo, chat=None, configure=None):
    lab = ROOT / f'Lab{day}'
    parser = argparse.ArgumentParser(description=f'День {day} · {title}')
    provider = parser.add_mutually_exclusive_group()
    provider.add_argument('--codex', action='store_true', help='Codex CLI (по умолчанию)')
    provider.add_argument('--live', action='store_true', help='Прямой OpenAI-совместимый API')
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--demo', action='store_true', help='Автоматический эксперимент')
    if chat is not None:
        modes.add_argument('--chat', action='store_true', help='Ручной чат')
    modes.add_argument('--show-results', type=Path, help='Сохранённый report.json без обращения к модели')
    parser.add_argument('--replay-steps', action='store_true', help='Показать все шаги сохранённого прогона')
    parser.add_argument('--model', help='Модель выбранного провайдера')
    parser.add_argument('--output-dir', type=Path, help='Папка нового прогона')
    if configure is not None:
        configure(parser)
    args = parser.parse_args()
    terminal = Terminal()
    ctx = None
    status, error = 'completed', None
    try:
        if args.show_results:
            return show_report(terminal, args.show_results, args.replay_steps)
        if not args.demo and not getattr(args, 'chat', False):
            terminal.panel(f'ДЕНЬ {day} · {title.upper()}', description + '\n\n'
                           + '1 · Эксперимент\n' + ('2 · Ручной чат\n' if chat else '')
                           + '3 · Сохранённые результаты\n0 · Выход', 'user')
            choices = {'0', '1', '3', '2'} if chat else {'0', '1', '3'}
            choice = terminal.input('Режим › ')
            while choice not in choices:
                choice = terminal.input('Выберите режим › ')
            if choice == '0':
                return 0
            if choice == '3':
                return show_report(terminal, lab / 'results' / 'terra-1' / 'report.json', args.replay_steps)
            args.demo = choice == '1'
        if args.live:
            settings = load_settings(ROOT / '.env')
            if args.model:
                settings['LLM_MODEL'] = args.model
            client = ChatClient(settings)
        else:
            client = CodexClient(args.model)
        output_dir = None
        if args.demo:
            output_dir = args.output_dir or lab / 'results' / f'local-{datetime.now():%Y%m%d-%H%M%S-%f}'
            output_dir = output_dir.resolve()
            if output_dir.exists() and any(output_dir.iterdir()):
                raise ValueError(f'Папка прогона уже содержит файлы: {output_dir}')
            output_dir.mkdir(parents=True, exist_ok=True)
        ctx = Context(args, terminal, client, output_dir, day, title, description)
        ctx.panel(f'ДЕНЬ {day} · {title.upper()}', description + '\n' + client.model_name, 'user')
        if args.demo:
            demo(ctx)
        else:
            chat(ctx)
    except EOFError:
        if args.demo:
            status, error = 'failed', 'Получен конец ввода во время эксперимента.'
    except KeyboardInterrupt:
        status, error = 'interrupted', 'Работа остановлена.'
    except (ClientError, OSError, ValueError, TypeError, KeyError) as problem:
        status, error = 'failed', str(problem)
    if ctx is not None:
        try:
            ctx.save(status, error)
        except OSError as problem:
            status, error = 'failed', f'Ошибка записи отчёта: {problem}'
    if error:
        terminal.panel('ПРОГОН ОСТАНОВЛЕН', error, 'error')
    return {'completed': 0, 'failed': 1, 'interrupted': 130}[status]
