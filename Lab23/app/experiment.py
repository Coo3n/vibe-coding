"""Сравнение выдачи для двух индексов и четырёх вариантов поиска."""

from pathlib import Path

from Lab22.questions import QUESTIONS, evidence_matches
from Lab23.app.retrieval import (DEFAULT_AFTER, DEFAULT_BEFORE, DEFAULT_MIN_SIMILARITY,
                                 SearchIndex, rewrite_query)


DEFAULT_INDEX_DIR = Path(__file__).resolve().parents[2] / 'Lab21' / 'data' / 'indexes'
MODES = {
    'vector': 'Вектор',
    'filtered': 'Вектор + порог',
    'hybrid': 'Вектор + BM25',
    'rewrite': 'Terra + вектор + BM25',
}
STRATEGIES = ('fixed', 'structural')
EXACT_CASES = {
    'Q02': ('Имя функции', 'Во время передачи смены в рабочей среде проверили записи бронирования, '
            'журнал смены, очередь инцидентов и статусы площадки. '),
    'Q04': ('Версия', 'В выгрузке отметили карточки площадок, бронирования и шаблоны уведомлений. '),
    'Q05': ('Код ошибки', 'На смене оператор сверил фамилию участника и сумму депозита. '),
}


def configure(parser):
    parser.add_argument('--index-dir', type=Path, default=DEFAULT_INDEX_DIR)
    parser.add_argument('--before', type=int, default=DEFAULT_BEFORE, help='Размер выдачи первого этапа')
    parser.add_argument('--after', type=int, default=DEFAULT_AFTER, help='Максимум чанков в контексте')
    parser.add_argument('--min-similarity', type=float, default=DEFAULT_MIN_SIMILARITY,
                        help='Нижняя граница cosine для варианта «Вектор + порог»')


def _indexes(args):
    if not 1 <= args.after <= args.before:
        raise ValueError('Требуется 1 ≤ top-K после поиска ≤ top-K до поиска.')
    if not 0 <= args.min_similarity <= 1:
        raise ValueError('Порог cosine должен принадлежать диапазону [0, 1].')
    return {strategy: SearchIndex(args.index_dir / f'{strategy}.json') for strategy in STRATEGIES}


def _search(index, query, mode, args):
    variant = 'hybrid' if mode == 'rewrite' else mode
    threshold = args.min_similarity if mode == 'filtered' else None
    return index.search(query, variant, before=args.before, after=args.after, min_similarity=threshold)


def _hit_row(hit, relevant=None):
    return {
        'chunk_id': hit.chunk['chunk_id'], 'source': hit.chunk['source'], 'section': hit.chunk['section'],
        'text': hit.chunk['text'], 'cosine': round(hit.vector_score, 5), 'bm25': round(hit.lexical_score, 5),
        'ranking_score': round(hit.score, 5), 'relevant': relevant,
    }


def _display_hits(hits):
    lines = []
    for rank, hit in enumerate(hits, start=1):
        mark = {True: ' ✓', False: ' ·', None: ''}[hit['relevant']]
        lines.append(f'{rank}. {hit["source"]} · {hit["section"]} · {hit["chunk_id"]}{mark}\n'
                     f'    cosine {hit["cosine"]:.3f} · BM25 {hit["bm25"]:.3f}')
    return '\n'.join(lines) or 'После фильтрации контекст пуст.'


def _check_exact_identifiers(ctx, indexes):
    """Проверить приоритет точных идентификаторов на фоне чужой тематики."""
    ctx.panel('ДОПОЛНИТЕЛЬНАЯ ПРОВЕРКА TOP-1',
              'Три вопроса с точными идентификаторами и лишним фоном. '
              'Сравниваем только первый результат. Эта проверка находится за рамками основной сводки.')
    rows = []
    for case in QUESTIONS:
        if case.id not in EXACT_CASES:
            continue
        label, background = EXACT_CASES[case.id]
        question = background + case.question
        ctx.panel(f'{case.id} · ВЫ', question, kind='user')
        for strategy, index in indexes.items():
            first = {}
            for mode in ('vector', 'hybrid'):
                hits = index.search(question, mode, before=ctx.args.before, after=1)
                first[mode] = [_hit_row(hit, evidence_matches(case, hit.chunk)) for hit in hits]
            ctx.record({'case': case.id, 'question': question, 'strategy': strategy, 'top1': first})
            rows.append((case.id, label, strategy,
                         *(any(hit['relevant'] for hit in first[mode]) for mode in ('vector', 'hybrid'))))
    ctx.table('Точные идентификаторы · попадание в top-1',
              ('Вопрос', 'Тип', 'Нарезка', 'Вектор', 'Вектор + BM25'), rows)


def run_demo(ctx):
    args = ctx.args
    indexes = _indexes(args)
    ctx.panel('КАК ПРОХОДИТ ПРОВЕРКА',
              f'{len(QUESTIONS)} вопросов с эталонными фрагментами по базе «Маяк». '
              f'Кандидатов на каждый этап поиска до {args.before}, в контексте до {args.after}. '
              f'Фильтрация оставляет чанки с cosine ≥ {args.min_similarity:.2f}. '
              'Один запрос Terra на вопрос даёт переформулировку для обеих нарезок. '
              'Отметка ✓ означает наличие размеченного фрагмента.')

    totals = {(strategy, mode): {'hits': 0, 'chunks': 0, 'unmarked': 0}
              for strategy in STRATEGIES for mode in MODES}
    details = []
    for case in QUESTIONS:
        ctx.panel(f'{case.id} · ВЫ', case.question, kind='user')
        rewrite = rewrite_query(ctx, case.question)
        ctx.panel(f'{case.id} · ЭТАЛОН', f'{case.source} · {case.section}\n{case.expected}')
        for strategy, index in indexes.items():
            for mode, name in MODES.items():
                query = rewrite if mode == 'rewrite' else case.question
                hits = [_hit_row(hit, evidence_matches(case, hit.chunk))
                        for hit in _search(index, query, mode, args)]
                found = any(hit['relevant'] for hit in hits)
                unmarked = sum(not hit['relevant'] for hit in hits)
                totals[strategy, mode]['hits'] += found
                totals[strategy, mode]['chunks'] += len(hits)
                totals[strategy, mode]['unmarked'] += unmarked
                details.append((case.id, strategy, mode, found))
                ctx.panel(f'{case.id} · {strategy} · {name}', _display_hits(hits))
                ctx.record({'case': case.id, 'question': case.question, 'search_query': query,
                            'strategy': strategy, 'variant': mode, 'expected': case.expected,
                            'gold_source': case.source, 'gold_section': case.section,
                            'gold_evidence': case.evidence, 'found': found,
                            'before': args.before, 'after': args.after,
                            'min_similarity': args.min_similarity if mode == 'filtered' else None,
                            'unmarked_chunks': unmarked, 'hits': hits})

    _check_exact_identifiers(ctx, indexes)
    labels = {'fixed': 'Фиксированная', 'structural': 'Структурная'}
    rows = [(labels[strategy], MODES[mode], f'{counts["hits"]}/{len(QUESTIONS)}',
             f'{counts["unmarked"]}/{counts["chunks"]}')
            for (strategy, mode), counts in totals.items()]
    conclusions = {
        'Лишние чанки': ('Чанки без размеченного фрагмента. Среди них могут быть '
                        'сопутствующие сведения.'),
        'Критерий сравнения': ('Попадания в четырёх режимах, при равенстве учитываем '
                                'меньшее число лишних чанков.'),
    }
    ranking = {strategy: (sum(totals[strategy, mode]['hits'] for mode in MODES),
                          -sum(totals[strategy, mode]['unmarked'] for mode in MODES))
               for strategy in STRATEGIES}
    best = [labels[strategy] for strategy in STRATEGIES if ranking[strategy] == max(ranking.values())]
    conclusions['Лучшая нарезка'] = best[0] if len(best) == 1 else 'Обе дали одинаковый результат.'
    for strategy in STRATEGIES:
        by_case = {(case, mode): found for case, key, mode, found in details if key == strategy}
        for left, right in (('vector', 'hybrid'), ('hybrid', 'rewrite')):
            gained = [case.id for case in QUESTIONS if not by_case[case.id, left] and by_case[case.id, right]]
            lost = [case.id for case in QUESTIONS if by_case[case.id, left] and not by_case[case.id, right]]
            description = f'{labels[strategy]} · {MODES[left]} → {MODES[right]}'
            conclusions[description] = f'Добавились {", ".join(gained) or "∅"}, пропали {", ".join(lost) or "∅"}.'
    ctx.finish(conclusions, columns=('Нарезка', 'Режим', 'Попадания', 'Лишние / все'), rows=rows)


def run_chat(ctx):
    args = ctx.args
    indexes = _indexes(args)
    ctx.panel('ПОИСК ПО БАЗЕ', 'Введите вопрос, чтобы сравнить оба индекса и четыре режима. /exit — завершить.')
    while True:
        try:
            question = ctx.terminal.input()
        except (EOFError, KeyboardInterrupt):
            break
        if question == '/exit':
            break
        if not question:
            continue
        ctx.panel('ВЫ', question, kind='user')
        rewrite = rewrite_query(ctx, question)
        for strategy, index in indexes.items():
            for mode, name in MODES.items():
                query = rewrite if mode == 'rewrite' else question
                hits = [_hit_row(hit) for hit in _search(index, query, mode, args)]
                ctx.panel(f'{strategy} · {name}', _display_hits(hits))
