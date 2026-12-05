"""День 25 · чат с RAG, источниками и сохранённой рабочей памятью."""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from Lab22.questions import check_answer, evidence_matches
from Lab23.app.retrieval import SearchIndex, rewrite_query
from Lab24.app.grounding import DEFAULT_THRESHOLD, describe_hits, grounded_answer
from Lab25.app.scenarios import SCENARIOS
from Lab25.app.session import Session
from rag_common import ClientError, run_cli

ROOT = Path(__file__).resolve().parents[1]
LAB = Path(__file__).resolve().parent
INDEX = ROOT / 'Lab21' / 'data' / 'indexes' / 'structural.json'
SESSION_PATH = LAB / 'data' / 'session.json'
HELP = (
    '/goal <цель> · /constraint <ограничение> · /note <уточнение>\n'
    '/memory · /history · /reset · /help · /exit'
)


def configure(parser):
    def positive(value):
        size = int(value)
        if size < 1:
            raise argparse.ArgumentTypeError('окно должно содержать хотя бы одно сообщение')
        return size

    def probability(value):
        threshold = float(value)
        if not 0 <= threshold <= 1:
            raise argparse.ArgumentTypeError('порог должен быть в диапазоне от 0 до 1')
        return threshold

    parser.add_argument('--index', type=Path, default=INDEX, help='Индекс Дня 21')
    parser.add_argument('--session', type=Path, default=SESSION_PATH, help='Файл истории ручного чата')
    parser.add_argument('--window', type=positive, default=4, help='Сообщений истории в одном запросе')
    parser.add_argument('--threshold', type=probability, default=DEFAULT_THRESHOLD, help='Минимальный cosine')


def display_hits(ctx, title, hits):
    ctx.panel(title, '\n'.join(
        f'{row["source"]} · {row["section"]} · {row["chunk_id"]} · cosine {row["cosine"]:.3f}'
        for row in describe_hits(hits)
    ) or 'Выдача пуста.')


def exchange(ctx, search, session, question, restore=True, compare=False):
    history, task = session.context()
    original_hits = search.search(question) if compare else []
    if compare:
        display_hits(ctx, 'ПОИСК · ИСХОДНЫЙ ВОПРОС', original_hits)
    query = rewrite_query(ctx, question, history=history, task=task) if restore else question
    if restore:
        ctx.panel('ВОССТАНОВЛЕННЫЙ ВОПРОС', query)
    hits = search.search(query)
    display_hits(ctx, 'ПОИСК · ' + ('ПОСЛЕ ВОССТАНОВЛЕНИЯ' if restore else 'ПОЛНЫЙ ВОПРОС'), hits)
    result = grounded_answer(ctx, question, hits, threshold=ctx.args.threshold, history=history, task=task)
    session.append(question, result)
    ctx.panel('АГЕНТ · ОТВЕТ И ИСТОЧНИКИ', result.display(), 'answer')
    return query, original_hits, hits, result


def gold_rank(case, hits):
    return next((rank for rank, hit in enumerate(hits, 1) if evidence_matches(case, hit.chunk)), None)


def hit_label(rank):
    return f'#{rank}' if rank is not None else 'промах'


def demo(ctx):
    search = SearchIndex(ctx.args.index)
    ctx.panel('КАК ПРОХОДИТ ПРОВЕРКА',
              '2 сценария по 15 реплик · в начале постановка задачи, в конце контрольный ответ.\n'
              '5 неполных вопросов ищем дважды по одному индексу и с одинаковым top-K.\n'
              'Сравниваем позиции нужного чанка. Ответ строится на восстановленной выдаче.\n'
              f'Последние {ctx.args.window} сообщений и рабочая память передаются раздельно.')
    probes, checkpoints, all_turns = [], [], []
    for scenario in SCENARIOS:
        state_path = ctx.output_dir / f'session-{scenario.id.lower()}.json'
        session = Session(state_path, ctx.args.window)
        session.start(scenario.goal, scenario.constraints, record_opening=True)
        ctx.panel(f'СЦЕНАРИЙ {scenario.id} · {scenario.title.upper()}', session.context()[1])
        ctx.panel('РЕПЛИКА 01 · ПОСТАНОВКА ЗАДАЧИ · ВЫ', session.history[0]['content'], 'user')
        for number, (dependent, case) in enumerate(scenario.turns, 1):
            # Reload at the last question to demonstrate the checkpoint survives a restart.
            checkpoint = number == len(scenario.turns)
            if checkpoint:
                session = Session(state_path, ctx.args.window)
            history, task = session.context()
            message_number = len(session.history) + 1
            if checkpoint:
                ctx.panel(f'ПАМЯТЬ ПОСЛЕ ЧТЕНИЯ С ДИСКА · КОНТРОЛЬНАЯ РЕПЛИКА {message_number + 1}',
                          {'сообщений на диске': len(session.history), 'в окне': len(history),
                           'рабочая память': task})
            ctx.panel(f'{scenario.id}{number:02} · РЕПЛИКА {message_number:02} · ВЫ', case.question, 'user')
            query, original, hits, result = exchange(ctx, search, session, case.question,
                                                     restore=dependent, compare=dependent)
            got_expected = result.status == 'answered' and check_answer(case, result.answer)
            row = {
                'scenario': scenario.id, 'turn': number, 'message': message_number,
                'dependent': dependent, 'question': case.question, 'query': query,
                'expected': case.expected, 'expected_source': case.source, 'expected_section': case.section,
                'before_rank': gold_rank(case, original) if dependent else None,
                'after_rank': gold_rank(case, hits),
                'raw_hits': describe_hits(original), 'hits': describe_hits(hits),
                'status': result.status, 'reason': result.reason, 'answer': result.answer,
                'sources': result.citations, 'expected_ok': got_expected, 'working_memory': task,
            }
            all_turns.append(row)
            ctx.record(row)
            if dependent:
                probes.append(row)
                ctx.panel('КОНТРОЛЬ ПОИСКА',
                          f'{case.source} · {case.section}\n'
                          f'Исходный вопрос: {hit_label(row["before_rank"])} · '
                          f'Восстановленный: {hit_label(row["after_rank"])}')
            if checkpoint:
                after = session.context()[1]
                persisted = task['goal'] == after['goal'] == scenario.goal
                complete = task['constraints'] == after['constraints'] == list(scenario.constraints)
                checks = {
                    'scenario': scenario.id, 'checkpoint_message': message_number + 1,
                    'goal_restored': persisted, 'constraints_restored': complete,
                    'clarified_restored': len(task['clarified']),
                    'opening_out_of_window': not any(msg['content'] == session.history[0]['content']
                                                     for msg in history),
                    'checkpoint_expected_ok': got_expected, 'checkpoint_sources': bool(result.citations),
                    'history_messages_after_answer': len(session.history),
                }
                checkpoints.append(checks)
                ctx.record({'kind': 'checkpoint', **checks})
    ctx.table('Неполные вопросы · попадание нужного чанка',
              ('Реплика', 'Буквальный запрос', 'Восстановленный запрос', 'Ожидание по ответу'),
              [(f'{row["scenario"]}{row["turn"]:02}', hit_label(row['before_rank']),
                hit_label(row['after_rank']), row['expected_ok']) for row in probes])
    ctx.table('Память на 15-й реплике',
              ('Сценарий', 'Цель', 'Ограничения', 'Уточнения', 'Постановка вне окна', 'Ожидаемый факт', 'Источники'),
              [(row['scenario'], row['goal_restored'], row['constraints_restored'],
                row['clarified_restored'], row['opening_out_of_window'], row['checkpoint_expected_ok'],
                row['checkpoint_sources']) for row in checkpoints])
    answered = sum(row['status'] == 'answered' for row in all_turns)
    with_sources = sum(bool(row['sources']) for row in all_turns)
    ctx.finish({
        'Нужный чанк · исходные вопросы': f'{sum(row["before_rank"] is not None for row in probes)}/{len(probes)}',
        'Нужный чанк · восстановленные вопросы': f'{sum(row["after_rank"] is not None for row in probes)}/{len(probes)}',
        'Контрольные факты в ответах': f'{sum(row["expected_ok"] for row in all_turns)}/{len(all_turns)}',
        'Содержательные ответы с источниками': f'{with_sources}/{answered}',
        'Ответы с источниками среди всех вопросов': f'{with_sources}/{len(all_turns)}',
        'Цель и ограничения восстановлены из файла': (
            f'{sum(row["goal_restored"] and row["constraints_restored"] for row in checkpoints)}/{len(checkpoints)}'
        ),
        '15-я реплика · ожидаемый факт с источником': (
            f'{sum(row["checkpoint_expected_ok"] and row["checkpoint_sources"] for row in checkpoints)}/{len(checkpoints)}'
        ),
    })


def chat(ctx):
    search = SearchIndex(ctx.args.index)
    session = Session(ctx.args.session, ctx.args.window)
    with session.locked():
        ctx.panel('РУЧНОЙ ЧАТ', f'Сообщений в истории: {len(session.history)}\n{HELP}')
        ctx.panel('РАБОЧАЯ ПАМЯТЬ', session.context()[1])
        while True:
            text = ctx.terminal.input()
            if not text:
                continue
            command, _, value = text.partition(' ')
            if command in ('/quit', '/exit'):
                return
            try:
                if command == '/goal':
                    session.start(value)
                    ctx.panel('НОВАЯ ЦЕЛЬ', session.context()[1])
                elif command in ('/constraint', '/note'):
                    session.remember('constraints' if command == '/constraint' else 'clarified', value)
                    ctx.panel('РАБОЧАЯ ПАМЯТЬ', session.context()[1])
                elif command == '/memory':
                    ctx.panel('РАБОЧАЯ ПАМЯТЬ', session.context()[1])
                elif command == '/history':
                    ctx.panel('ИСТОРИЯ С ИСТОЧНИКАМИ', session.history)
                elif command == '/reset':
                    session.reset()
                    ctx.panel('НОВЫЙ ДИАЛОГ', 'История и рабочая память очищены.')
                elif command == '/help':
                    ctx.panel('КОМАНДЫ', HELP)
                elif command.startswith('/'):
                    raise ValueError('Неизвестная команда. Список: /help')
                else:
                    ctx.panel('ВЫ', text, 'user')
                    exchange(ctx, search, session, text)
            except (ClientError, ValueError) as error:
                ctx.panel('ОШИБКА', str(error), 'error')


if __name__ == '__main__':
    raise SystemExit(run_cli(day=25, title='RAG с памятью диалога',
                             description='История и рабочая память · восстановление вопроса · источники',
                             demo=demo, chat=chat, configure=configure))
