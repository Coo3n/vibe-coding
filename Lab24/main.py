"""Лабораторная № 24 — источники, цитаты, отказ при слабом контексте."""

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from Lab22.questions import QUESTIONS, check_answer
from Lab23.app.retrieval import SearchIndex
from Lab24.app.grounding import DEFAULT_THRESHOLD, describe_hits, grounded_answer
from rag_common import ClientError, read_json, run_cli

ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / 'Lab21' / 'data' / 'indexes' / 'structural.json'
TRAPS = (
    ('T01', 'Наклон тактильной мнемосхемы?', 'Маршрут без ступеней'),
    ('T02', 'Каков ежедневный лимит SMS на одного организатора при сбое доставки NTN-204?', 'Сбой доставки'),
    ('T03', 'По какому QR-коду бухгалтер проверяет возврат депозита в «Маяке»?', 'Возврат депозита'),
    ('T04', 'Какое значение MAYAK_RELEASE_TRACK используется в рабочей среде для региона Владивосток?', 'Рабочая среда'),
    ('T05', 'Какой пароль по умолчанию у файла venues-attendance-v3.csv при экспорте посещений?', 'Экспорт посещений'),
)


def configure(parser):
    def probability(value):
        number = float(value)
        if not 0 <= number <= 1:
            raise argparse.ArgumentTypeError('порог должен быть в диапазоне от 0 до 1')
        return number

    parser.add_argument('--index', type=Path, default=INDEX, help='JSON индекса Дня 21')
    parser.add_argument('--threshold', type=probability, default=DEFAULT_THRESHOLD,
                        help=f'Порог косинусной релевантности (по умолчанию {DEFAULT_THRESHOLD})')


def inspect_claims(ctx, rows):
    cases = [{
        'id': row['id'], 'question': row['question'], 'expected': row['expected'],
        'claims': [{'text': claim['text'], 'quotes': [entry['quote'] for entry in claim['citations']]}
                   for claim in row['claims']],
    } for row in rows if row['status'] == 'answered']
    if not cases:
        return {}
    prompt = (
        'Проверь, подтверждают ли дословные цитаты все утверждения по смыслу, учитывая вопрос. '
        'Проверяй только цитаты каждого утверждения, не используй внешние знания. '
        'Все существенные детали, числа и условия должны следовать из цитат. '
        'Поле expected — контрольный факт, оно не является доказательством. '
        'Верни JSON-объект, где каждый ID соответствует объекту '
        '{"supported":true|false,"reason":"краткая причина по-русски"}.'
    )
    for attempt in range(2):
        raw = ctx.call('Отдельная сверка смысла цитат' + (' · повтор формата' if attempt else ''), [
            {'role': 'system', 'content': prompt},
            {'role': 'user', 'content': json.dumps(cases, ensure_ascii=False)},
        ])
        try:
            verdicts = read_json(raw)
        except ValueError:
            continue
        if isinstance(verdicts, dict) and all(
            isinstance(verdicts.get(case['id']), dict)
            and type(verdicts[case['id']].get('supported')) is bool
            and isinstance(verdicts[case['id']].get('reason'), str)
            for case in cases
        ):
            return {case['id']: verdicts[case['id']] for case in cases}
    raise ClientError('Сверка смысла не вернула проверяемый список оценок.')


def ask(ctx, search, question):
    hits = search.search(question, variant='hybrid')
    evidence = describe_hits(hits)
    ctx.panel('НАЙДЕННЫЕ ФРАГМЕНТЫ', '\n'.join(
        f'{entry["source"]} · {entry["section"]} · {entry["chunk_id"]} · cosine {entry["cosine"]:.3f}'
        for entry in evidence
    ) or 'Выдача пуста.')
    result = grounded_answer(ctx, question, hits, ctx.args.threshold)
    ctx.panel('АГЕНТ · ПРОВЕРЕННЫЙ ОТВЕТ', result.display(), 'answer')
    return result, evidence


def demo(ctx):
    search = SearchIndex(ctx.args.index)
    ctx.panel('КАК ПРОХОДИТ ПРОВЕРКА',
              f'{len(search.chunks)} чанков · {search.strategy} · гибридный поиск\n'
              f'Порог cosine {ctx.args.threshold:.2f} · точное совпадение цитаты с найденным чанком\n'
              '10 контрольных вопросов и 5 похожих вопросов без ответа в документации.')
    rows = []
    for question in QUESTIONS:
        ctx.panel(f'{question.id} · ВЫ', question.question, 'user')
        ctx.panel('ОЖИДАНИЕ', f'{question.expected}\n{question.source} · {question.section}')
        result, evidence = ask(ctx, search, question.question)
        row = dict(asdict(result), id=question.id, question=question.question, expected=question.expected,
                   kind='control', answer=result.answer, evidence=evidence,
                   expected_ok=result.status == 'answered' and check_answer(question, result.answer))
        rows.append(row)
        ctx.record(row)
    for identifier, question, nearby in TRAPS:
        ctx.panel(f'{identifier} · ВОПРОС-ЛОВУШКА · ВЫ', question, 'user')
        ctx.panel('БЛИЗКАЯ ТЕМА', nearby)
        result, evidence = ask(ctx, search, question)
        row = dict(asdict(result), id=identifier, question=question, expected='Ответа в базе нет.',
                   kind='trap', answer=result.answer, evidence=evidence)
        rows.append(row)
        ctx.record(row)
    audit = inspect_claims(ctx, rows)
    checks, traps = rows[:len(QUESTIONS)], rows[len(QUESTIONS):]
    for row in rows:
        row['semantic_audit'] = audit.get(row['id'])
    proposed = sum(row['quoted'] for row in rows)
    unmatched = sum(row['unmatched'] for row in rows)
    refusals = sum(row['status'] == 'unknown' for row in traps)
    ctx.table('Контрольные вопросы',
              ('ID', 'Источники', 'Цитаты', 'Смысл подтверждён', 'Ожидание'),
              [(row['id'], len(row['citations']), row['quoted'] - row['unmatched'],
                audit[row['id']]['supported'] if row['id'] in audit else None, row['expected_ok'])
               for row in checks])
    ctx.table('Вопросы-ловушки', ('ID', 'Ответ', 'Причина', 'Статус модели'),
              [(row['id'], row['status'], row['reason'], row['raw_status']) for row in traps])
    ctx.finish({
        'Ответы с источниками': f'{sum(bool(row["citations"]) for row in checks)}/{len(checks)}',
        'Смысл подтверждён отдельной сверкой Terra': f'{sum(audit.get(row["id"], {}).get("supported", False) for row in checks)}/{len(checks)}',
        'Ожидаемый факт': f'{sum(row["expected_ok"] for row in checks)}/{len(checks)}',
        'Дословно не найдены среди предложенных цитат': f'{unmatched}/{proposed}',
        'Отказы на ловушках': f'{refusals}/{len(traps)}',
        'Выдано ответов на ловушки': f'{len(traps) - refusals}/{len(traps)}',
        'Модель попыталась ответить на ловушки': f'{sum(row["raw_status"] == "answered" for row in traps)}/{len(traps)}',
        'Отсечено по порогу до модели': sum(row['reason'] == 'low_relevance' for row in rows),
    })


def chat(ctx):
    search = SearchIndex(ctx.args.index)
    ctx.panel('ПРОВЕРКА ИСТОЧНИКОВ', 'Задайте вопрос о «Маяке». Для выхода введите /exit.')
    while True:
        question = ctx.terminal.input()
        if question in ('/exit', '/quit'):
            return
        if question:
            ask(ctx, search, question)


if __name__ == '__main__':
    raise SystemExit(run_cli(day=24, title='Цитаты и антигаллюцинации',
                             description='Гибридный RAG · дословные цитаты · отказ при слабом контексте',
                             demo=demo, chat=chat, configure=configure))
