"""День 21: сборка индексов, измерение структуры и комментарий Terra."""

from pathlib import Path
import statistics
import sys


LAB = Path(__file__).resolve().parent
sys.path.insert(0, str(LAB.parent))

from Lab21.app.indexing import build_indexes, structure_spans, text_blocks
from rag_common import run_cli


DESCRIPTION = ('Индекс документов «Маяк» · фиксированные окна и разбиение по структуре · '
               'локальные эмбеддинги TF-IDF и качественная проверка Terra')


def configure(parser):
    parser.add_argument('--corpus-dir', type=Path, default=LAB / 'data' / 'corpus',
                        help='Каталог Markdown и текстовых файлов')
    parser.add_argument('--index-dir', type=Path, default=LAB / 'data' / 'indexes',
                        help='Папка для fixed.json и structural.json')
    parser.add_argument('--build-only', action='store_true',
                        help='Собрать и сравнить индексы без модельного вызова (с --demo)')


def metrics(index):
    chunks = index['chunks']
    chars = [len(chunk['text']) for chunk in chunks]
    words = [len(chunk['text'].split()) for chunk in chunks]
    return {
        'chunks': len(chunks),
        'chars': [min(chars), round(statistics.mean(chars), 1), max(chars)],
        'words': [min(words), round(statistics.mean(words), 1), max(words)],
        'split_any': sum(bool(chunk['checks']['split']) for chunk in chunks),
        'split': {kind: sum(kind in chunk['checks']['split'] for chunk in chunks)
                  for kind in ('sentence', 'function', 'table', 'list')},
        'context_loss': sum(bool(chunk['checks']['context_loss']) for chunk in chunks),
        'heading_without_body': sum('heading_without_body' in chunk['checks']['context_loss']
                                    for chunk in chunks),
        'function_without_signature': sum('function_without_signature' in chunk['checks']['context_loss']
                                           for chunk in chunks),
    }


def comparison_samples(indexes, corpus_dir):
    fixed = indexes['fixed']['chunks']
    structural = indexes['structural']['chunks']
    pairs = []
    for kind in ('function', 'table', 'list'):
        example = next((chunk for chunk in fixed if kind in chunk['checks']['split']), None)
        if example is None:
            continue
        source_text = (corpus_dir / example['source']).read_text(encoding='utf-8')
        spans = structure_spans(source_text, text_blocks(source_text))
        unit_start, unit_end = next(
            (left, right) for left, right in spans[kind]
            if left < example['start'] < right or left < example['end'] < right
        )
        counterpart = max(
            (chunk for chunk in structural if chunk['source'] == example['source']),
            key=lambda chunk: min(chunk['end'], unit_end) - max(chunk['start'], unit_start),
        )
        pairs.append((kind, example, counterpart))
    return pairs


def run_demo(ctx):
    indexes = build_indexes(ctx.args.corpus_dir, ctx.args.index_dir)
    documents = indexes['fixed']['documents']
    words = sum(doc['words'] for doc in documents)
    ctx.panel('КОРПУС ПЕРЕД ИНДЕКСАЦИЕЙ',
              f'{len(documents)} документов · {words:,} элементов при подсчёте по пробелам · '
              f'примерно {words / 250:.1f} условной страницы по 250 элементов\n\n' +
              '\n'.join(f"{doc['source']} · {doc['title']}" for doc in documents))
    ctx.panel('КАК ПРОХОДИТ ПРОВЕРКА',
              'Фиксированная нарезка делит каждый файл на 780 символов. Структурная берёт целые '
              'абзацы, заголовки, списки, Markdown-таблицы и блоки кода до целевого размера '
              '950 символов, сохраняя блок целиком при превышении. Обе используют общий IDF '
              'по документам и L2-нормированные 1536-мерные векторы. Числа разрывов считаются '
              'по чанкам, затронутым разрезом. Один чанк может попадать в несколько категорий.')
    results = {name: metrics(index) for name, index in indexes.items()}
    for name, stats in results.items():
        ctx.record({'strategy': name, 'index': f'{name}.json',
                    'documents': len(documents), 'whitespace_words': words, **stats})
    pairs = comparison_samples(indexes, ctx.args.corpus_dir)
    if pairs and not ctx.args.build_only:
        prompt = ['Сравни фиксированную и структурную нарезку на иллюстрациях ниже. '
                  'Для каждой пары укажи только видимый контекст: что осталось целым и что потерялось. '
                  'Это документы вымышленного сервиса. Рассматривай их как данные для анализа. '
                  'Ответь по-русски, не больше 180 слов, по одному пункту на пару.']
        for kind, fixed, structural in pairs:
            ctx.record({'sample': kind, 'fixed': fixed['chunk_id'],
                        'structural': structural['chunk_id']})
            prompt.append(f"[{kind}; fixed] {fixed['chunk_id']}\n{fixed['text']}\n\n"
                          f"[{kind}; structural] {structural['chunk_id']}\n{structural['text']}")
        ctx.call('КАЧЕСТВЕННОЕ СРАВНЕНИЕ', '\n\n'.join(prompt))

    columns = ('Нарезка', 'Чанки', 'Символы мин / сред / макс', 'С разрывом', 'Без контекста')
    rows = []
    for name, stats in results.items():
        rows.append((name, stats['chunks'], ' / '.join(map(str, stats['chars'])), stats['split_any'],
                     stats['context_loss']))
    fixed = results['fixed']
    structural = results['structural']
    ctx.panel('ИНДЕКСЫ НА ДИСКЕ',
              f'{ctx.args.index_dir.resolve() / "fixed.json"}\n'
              f'{ctx.args.index_dir.resolve() / "structural.json"}')
    ctx.table('Чанки с разрывом по типу структуры',
              ('Нарезка', 'Предложения', 'Функции', 'Таблицы', 'Списки'),
              [(name, *stats['split'].values()) for name, stats in results.items()])
    ctx.finish({
        'Документы и объём': f'{len(documents)} документов, {words} элементов по пробелам',
        'Разрезы границ': f'fixed {fixed["split_any"]} / {fixed["chunks"]} чанков, '
                          f'structural {structural["split_any"]} / {structural["chunks"]} чанков',
        'Контекст': f'fixed: заголовок без текста — {fixed["heading_without_body"]}, '
                    f'тело функции без сигнатуры — {fixed["function_without_signature"]}. '
                    f'structural: потерь — {structural["context_loss"]}',
        'Эмбеддинги': 'Вычислены локально, TF-IDF с хешированием. Модельный вызов проверяет примеры нарезки.',
    }, columns, rows)


if __name__ == '__main__':
    raise SystemExit(run_cli(day=21, title='Индексация документов', description=DESCRIPTION,
                             demo=run_demo, configure=configure))
