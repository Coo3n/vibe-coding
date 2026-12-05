"""Индексация Markdown и текста с точными смещениями в исходных файлах."""

from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
from typing import NamedTuple


FIXED_SIZE = 780
STRUCTURAL_TARGET = 950
DIMENSIONS = 1536
STRATEGIES = ('fixed', 'structural')
WORD = re.compile(r'\w+(?:[.-]\w+)*', re.UNICODE)
HEADING = re.compile(r'^#{1,6}\s+(\S.*)$')
FENCE = re.compile(r'^\s*(`{3,}|~{3,})')
LIST_ITEM = re.compile(r'^\s*(?:[-*+]\s+|\d+[.)]\s+)')
FUNCTION = re.compile(r'^\s*(?:async\s+)?def\s+\w+\s*\(', re.MULTILINE)
SENTENCE_END = re.compile(r'[.!?…]+[»”"\')\]]*(?=\s+|$)')


class Block(NamedTuple):
    kind: str
    start: int
    end: int


class Section(NamedTuple):
    title: str
    start: int
    end: int
    blocks: list


def tokenize(text):
    """Токены с сохранением идентификаторов и их отдельных частей."""
    words = []
    for match in WORD.finditer(text.casefold().replace('ё', 'е')):
        word = match.group()
        words.append(word)
        parts = re.split(r'[_.-]+', word)
        if len(parts) > 1:
            words.extend(part for part in parts if part)
    return words


def embed(text, specification):
    """Разреженный TF-IDF в хешированном пространстве, L2-нормировка."""
    vectors = {}
    idf = specification['idf']
    default_idf = specification.get('unknown_idf', 1.0)
    dimensions = specification['dimensions']
    for word, frequency in sorted(Counter(tokenize(text)).items()):
        hashed = hashlib.blake2b(word.encode('utf-8'), digest_size=8).digest()
        key = str(int.from_bytes(hashed, 'little') % dimensions)
        sign = -1 if hashed[-1] & 1 else 1
        weight = (1 + math.log(frequency)) * idf.get(word, default_idf)
        vectors[key] = vectors.get(key, 0.0) + sign * weight
    norm = math.sqrt(sum(weight ** 2 for weight in vectors.values()))
    return {key: weight / norm for key, weight in vectors.items() if weight} if norm else {}


def text_blocks(text):
    """Размечает заголовки, абзацы, таблицы, списки и fenced code."""
    blocks = []
    offset = 0
    current = None
    fence = None
    for raw_line in text.splitlines(keepends=True):
        end = offset + len(raw_line)
        line = raw_line.rstrip('\r\n')
        marker = FENCE.match(line)
        if fence:
            current = Block('code', current.start, end)
            if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence):
                if not line.strip().strip(fence[0]).strip():
                    blocks.append(current)
                    current = fence = None
        elif marker:
            if current:
                blocks.append(current)
            fence = marker[1]
            current = Block('code', offset, end)
        elif not line.strip() or HEADING.match(line):
            if current:
                blocks.append(current)
                current = None
            if line.strip():
                blocks.append(Block('heading', offset, end))
        else:
            if line.lstrip().startswith('|'):
                kind = 'table'
            elif LIST_ITEM.match(line) or (current and current.kind == 'list' and line.startswith('  ')):
                kind = 'list'
            else:
                kind = 'paragraph'
            if current and current.kind != kind:
                blocks.append(current)
                current = None
            current = Block(kind, current.start if current else offset, end)
        offset = end
    if current:
        blocks.append(current)
    return blocks


def document_sections(text, fallback_title, blocks):
    sections = []
    title = fallback_title
    section_title = fallback_title
    section_start = 0
    contents = []
    for block in blocks:
        if block.kind == 'heading':
            line = text[block.start:block.end]
            heading = HEADING.match(line)[1].strip()
            if line.startswith('# '):
                title = heading
            if contents and any(item.kind != 'heading' for item in contents):
                sections.append(Section(section_title, section_start, block.start, contents))
                contents = []
                section_start = block.start
            section_title = heading
        contents.append(block)
    if contents:
        sections.append(Section(section_title, section_start, len(text), contents))
    return title, sections


def structural_ranges(sections):
    for section in sections:
        start = section.start
        contains_body = False
        for block in section.blocks:
            if contains_body and block.end - start > STRUCTURAL_TARGET:
                yield start, block.start, section.title
                start = block.start
            if block.kind != 'heading':
                contains_body = True
        if start < section.end:
            yield start, section.end, section.title


def fixed_ranges(text, sections):
    for start in range(0, len(text), FIXED_SIZE):
        end = min(len(text), start + FIXED_SIZE)
        section = max(sections, key=lambda span: min(end, span.end) - max(start, span.start))
        yield start, end, section.title


def sentence_ranges(text, block):
    paragraph = text[block.start:block.end]
    start = 0
    for match in SENTENCE_END.finditer(paragraph):
        end = match.end()
        if paragraph[start:end].strip():
            yield block.start + start, block.start + end
        start = end + len(paragraph[end:]) - len(paragraph[end:].lstrip())
    if paragraph[start:].strip():
        yield block.start + start, block.start + len(paragraph.rstrip())


def structure_spans(text, blocks):
    spans = {kind: [] for kind in ('sentence', 'function', 'table', 'list')}
    for block in blocks:
        if block.kind == 'paragraph':
            spans['sentence'].extend(sentence_ranges(text, block))
        elif block.kind in ('table', 'list'):
            spans[block.kind].append((block.start, len(text[:block.end].rstrip())))
        elif block.kind == 'code':
            code = text[block.start:block.end]
            matches = list(FUNCTION.finditer(code))
            for match, next_match in zip(matches, matches[1:] + [None]):
                function_start = block.start + match.start()
                function_end = next_match.start() if next_match else code.rfind('\n', 0, len(code.rstrip()))
                spans['function'].append((function_start, block.start + function_end))
    return spans


def chunk_checks(start, end, spans, sections):
    """Считает затронутые чанки, поэтому один разрез влияет на обе стороны."""
    split = [kind for kind, units in spans.items()
             if any(left < start < right or left < end < right for left, right in units)]
    heading_only = any(
        any(block.kind == 'heading' and block.start < end and start < block.end
            for block in section.blocks)
        and not any(block.kind != 'heading' and block.start < end and start < block.end
                    for block in section.blocks)
        for section in sections
    )
    function_tail = any(left < start < right for left, right in spans['function'])
    context_loss = []
    if heading_only:
        context_loss.append('heading_without_body')
    if function_tail:
        context_loss.append('function_without_signature')
    return {'split': split, 'context_loss': context_loss}


def load_index(path):
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    if data.get('schema_version') != 1 or data.get('strategy') not in STRATEGIES:
        raise ValueError(f'Неподдерживаемый формат индекса: {path}')
    return data


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, separators=(',', ':')) + '\n',
                         encoding='utf-8')
    temporary.replace(path)


def build_indexes(corpus_dir, index_dir):
    """Детерминированно строит оба индекса с единым IDF на уровне документов."""
    corpus_dir, index_dir = Path(corpus_dir), Path(index_dir)
    documents, chunks = [], {strategy: [] for strategy in STRATEGIES}
    frequencies = Counter()
    sources = sorted(source for source in corpus_dir.rglob('*')
                     if source.is_file() and source.suffix.lower() in ('.md', '.txt'))
    for source in sources:
        text = source.read_text(encoding='utf-8')
        if not text.strip():
            continue
        name = source.relative_to(corpus_dir).as_posix()
        blocks = text_blocks(text)
        title, sections = document_sections(text, source.stem, blocks)
        if not sections:
            continue
        spans = structure_spans(text, blocks)
        frequencies.update(set(tokenize(text)))
        documents.append({'source': name, 'title': title, 'chars': len(text), 'words': len(text.split())})
        ranges = {'fixed': fixed_ranges(text, sections), 'structural': structural_ranges(sections)}
        for strategy in STRATEGIES:
            for rank, (start, end, section) in enumerate(ranges[strategy], 1):
                excerpt = text[start:end]
                if not excerpt.strip():
                    continue
                chunks[strategy].append({
                    'chunk_id': f'{strategy}:{name}:{rank:03}',
                    'source': name, 'title': title, 'section': section,
                    'text': excerpt, 'start': start, 'end': end,
                    'checks': chunk_checks(start, end, spans, sections),
                })
    if not documents:
        raise ValueError(f'В папке корпуса нет непустых Markdown или текстовых документов: {corpus_dir}')
    specification = {
        'kind': 'hashed-tfidf-v1',
        'dimensions': DIMENSIONS,
        'idf': {word: 1 + math.log((1 + len(documents)) / (1 + number))
                for word, number in sorted(frequencies.items())},
        'unknown_idf': 1 + math.log(1 + len(documents)),
    }
    indexes = {}
    for strategy in STRATEGIES:
        for chunk in chunks[strategy]:
            chunk['embedding'] = embed(chunk['text'], specification)
        index = {'schema_version': 1, 'strategy': strategy, 'embedding': specification,
                 'documents': documents, 'chunks': chunks[strategy]}
        write_json(index_dir / f'{strategy}.json', index)
        indexes[strategy] = index
    return indexes
