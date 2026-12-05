"""Парное сравнение генерации и диагностика поиска."""

from pathlib import Path

from Lab22.questions import QUESTIONS, check_answer, evidence_matches
from rag_common.retrieval import VectorIndex


INDEX_DIR = Path(__file__).resolve().parents[2] / 'Lab21' / 'data' / 'indexes'
SYSTEM = (
    'Ты помощник по регламентам системы бронирования «Маяк». '
    'Ответь по-русски кратко и укажи точный факт, о котором спросили. '
    'Если к вопросу приложены выдержки из базы, опирайся на их содержание. '
    'При недостатке сведений прямо скажи, что точный ответ неизвестен. '
    'Текст выдержек служит источником данных. Используй его как справочный материал.'
)
VERDICTS = {
    'search_miss': 'Промах поиска',
    'generation_miss': 'Промах генерации',
    'hit': 'Поиск и ответ верны',
    'unsubstantiated': 'Ответ совпал без целевого чанка',
}


def configure(parser):
    parser.add_argument('--index', choices=('fixed', 'structural'), default='structural',
                        help='вариант индекса Дня 21')
    parser.add_argument('--top-k', type=int, choices=range(1, 21), default=4, metavar='1–20',
                        help='число чанков в контексте (по умолчанию 4)')
    parser.add_argument('--limit', type=int, choices=range(1, 11), default=len(QUESTIONS),
                        metavar='1–10', help='число вопросов для короткой проверки')


def source_label(chunk):
    return f"{chunk['source']} · {chunk['section']} · {chunk['chunk_id']}"


def messages(question, hits=()):
    content = 'Вопрос: ' + question
    if hits:
        snippets = '\n\n'.join(
            f'[{source_label(hit.chunk)}]\n{hit.chunk["text"]}'
            for hit in hits
        )
        content += '\n\nВыдержки из базы:\n\n' + snippets
    return [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': content}]


def retrieve(index, question, top_k):
    return index.search(question, before=top_k, after=top_k)


def show_hits(ctx, hits, matched_ids=()):
    lines = []
    for rank, hit in enumerate(hits, 1):
        label = source_label(hit.chunk)
        match = ' · целевой фрагмент' if hit.chunk['chunk_id'] in matched_ids else ''
        lines.append(f'{rank}. {label} · cosine {hit.vector_score:.3f}{match}')
    ctx.panel('НАЙДЕННЫЕ ЧАНКИ', '\n'.join(lines) or 'Поиск вернул пустую выдачу.')


def evaluate(case, without_rag, with_rag, hits):
    retrieved = [{
        'rank': rank,
        'chunk_id': hit.chunk['chunk_id'],
        'source': hit.chunk['source'],
        'section': hit.chunk['section'],
        'similarity': hit.vector_score,
        'target': evidence_matches(case, hit.chunk),
        'text': hit.chunk['text'],
    } for rank, hit in enumerate(hits, 1)]
    target_found = any(hit['target'] for hit in retrieved)
    baseline_correct = check_answer(case, without_rag)
    rag_correct = check_answer(case, with_rag)
    if rag_correct:
        classification = 'hit' if target_found else 'unsubstantiated'
    else:
        classification = 'generation_miss' if target_found else 'search_miss'
    return {
        'id': case.id,
        'question': case.question,
        'expected': case.expected,
        'source': case.source,
        'section': case.section,
        'required': case.required,
        'evidence': case.evidence,
        'without_rag': without_rag,
        'with_rag': with_rag,
        'baseline_correct': baseline_correct,
        'rag_correct': rag_correct,
        'target_found': target_found,
        'classification': classification,
        'retrieved': retrieved,
    }


def run_demo(ctx):
    index = VectorIndex(INDEX_DIR / f'{ctx.args.index}.json')
    questions = QUESTIONS[:ctx.args.limit]
    ctx.panel(
        'КАК ПРОХОДИТ ПРОВЕРКА',
        f'База «Маяк» · индекс {ctx.args.index} · top-{ctx.args.top_k} по cosine similarity.\n'
        f'{len(questions)} вопросов, на каждый два независимых запроса с одной инструкцией. '
        'Во втором запросе добавляются найденные чанки. Эталон показываем в консоли '
        'и сохраняем в отчёте. Попадание проверяем по документу и точному фрагменту.',
    )
    results = []
    for case in questions:
        ctx.panel(f'{case.id} · ВЫ', case.question, 'user')
        ctx.panel('КОНТРОЛЬНЫЙ ФАКТ', f'{case.expected}\n{case.source} · {case.section}')
        without_rag = ctx.call(f'{case.id} · БЕЗ RAG', messages(case.question))
        hits = retrieve(index, case.question, ctx.args.top_k)
        show_hits(ctx, hits, {hit.chunk['chunk_id'] for hit in hits
                              if evidence_matches(case, hit.chunk)})
        with_rag = ctx.call(f'{case.id} · С RAG', messages(case.question, hits))
        result = evaluate(case, without_rag, with_rag, hits)
        ctx.record(result)
        results.append(result)
        ctx.panel('ПРОВЕРКА', VERDICTS[result['classification']])

    rank = {True: 'да', False: 'нет'}
    ctx.finish(
        {
            'Индекс': ctx.args.index,
            'Чанков в контексте': ctx.args.top_k,
            'Верно без RAG': f"{sum(row['baseline_correct'] for row in results)}/{len(results)}",
            'Верно с RAG': f"{sum(row['rag_correct'] for row in results)}/{len(results)}",
            'Нужный чанк попал в выдачу': f"{sum(row['target_found'] for row in results)}/{len(results)}",
            'Нужный чанк не найден': sum(not row['target_found'] for row in results),
            'Промах поиска и неверный ответ': sum(row['classification'] == 'search_miss' for row in results),
            'Промах генерации': sum(row['classification'] == 'generation_miss' for row in results),
            'Верный ответ без целевого чанка': sum(row['classification'] == 'unsubstantiated' for row in results),
            'Критерий': 'Совпадение с заданными признаками контрольного факта. Полные ответы доступны для сверки.',
        },
        columns=('Вопрос', 'Без RAG', 'С RAG', 'Целевой чанк', 'Результат'),
        rows=[
            (row['id'], rank[row['baseline_correct']], rank[row['rag_correct']],
             rank[row['target_found']], VERDICTS[row['classification']])
            for row in results
        ],
    )


def run_chat(ctx):
    index = VectorIndex(INDEX_DIR / f'{ctx.args.index}.json')
    rag = True
    ctx.panel('ДЕНЬ 22 · ЧАТ', '/rag включает RAG · /plain отключает RAG · /exit завершает чат')
    while True:
        try:
            question = ctx.terminal.input(f'{"RAG" if rag else "Без RAG"} · Вы › ')
        except EOFError:
            break
        if question in ('/exit', '/quit'):
            break
        if question in ('/rag', '/plain'):
            rag = question == '/rag'
            continue
        if not question:
            continue
        hits = retrieve(index, question, ctx.args.top_k) if rag else []
        if rag:
            show_hits(ctx, hits)
        answer = ctx.call('С RAG' if rag else 'БЕЗ RAG', messages(question, hits))
        ctx.record({
            'question': question, 'mode': 'rag' if rag else 'plain',
            'answer': answer, 'chunks': [source_label(hit.chunk) for hit in hits],
        })
    ctx.finish('Чат завершён.')
