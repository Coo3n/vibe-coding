"""Поиск по эмбеддингам и BM25 с объединением рангов RRF."""

import json
import math
import re
from collections import Counter

from Lab21.app.indexing import tokenize
from rag_common.retrieval import Hit, VectorIndex


DEFAULT_BEFORE = 10
DEFAULT_AFTER = 4
DEFAULT_MIN_SIMILARITY = 0.18
RRF_OFFSET = 20
BM25_K1 = 1.5
BM25_B = 0.75
STOP_WORDS = frozenset((
    'а в во где для до и из или как к какой какая какое какие когда чему ли на над '
    'нужен нужно о об от по под при с со так то у что чтобы это я мы он она '
    'they the what which how of and a to in for is it'
).split())
IDENTIFIER = re.compile(r'\b(?:\w+(?:[.-]\w+)+|\w*_\w+|[A-Z]{3,})\b')


def bm25_terms(text):
    return [word for word in tokenize(text) if word not in STOP_WORDS]


class SearchIndex(VectorIndex):
    def __init__(self, index_path):
        super().__init__(index_path)
        self.terms = [Counter(bm25_terms(chunk['text'])) for chunk in self.chunks]
        self.lengths = [sum(counts.values()) for counts in self.terms]
        self.average_length = sum(self.lengths) / max(1, len(self.chunks)) or 1.0
        self.document_frequency = Counter(term for counts in self.terms for term in counts)

    def _lexical_scores(self, query):
        query_terms = set(bm25_terms(query)) & self.document_frequency.keys()
        idf = {term: math.log1p((len(self.chunks) - self.document_frequency[term] + 0.5)
                               / (self.document_frequency[term] + 0.5))
               for term in sorted(query_terms)}
        scores = []
        for counts, length in zip(self.terms, self.lengths):
            normalizer = BM25_K1 * (1 - BM25_B + BM25_B * length / self.average_length)
            scores.append(sum(idf[term] * counts[term] * (BM25_K1 + 1)
                              / (counts[term] + normalizer) for term in idf))
        return scores

    def search(self, query, variant='hybrid', before=DEFAULT_BEFORE,
               after=DEFAULT_AFTER, min_similarity=None):
        if variant not in ('vector', 'filtered', 'hybrid'):
            raise ValueError(f'Неизвестный вариант поиска: {variant}')
        if not 1 <= after <= before:
            raise ValueError('Требуется 1 ≤ top-K после поиска ≤ top-K до поиска.')
        if min_similarity is not None and not 0 <= min_similarity <= 1:
            raise ValueError('Порог cosine должен принадлежать диапазону [0, 1].')

        vector_scores = self._vector_scores(query)
        lexical_scores = self._lexical_scores(query) if variant == 'hybrid' else [0.] * len(self.chunks)
        vector_rank = self._rank(vector_scores, before)
        if variant == 'hybrid':
            lexical_rank = self._rank(lexical_scores, before)
            scores = Counter()
            for ranking in (vector_rank, lexical_rank):
                for rank, position in enumerate(ranking, start=1):
                    scores[position] += 1 / (RRF_OFFSET + rank)
            positions = sorted(scores, key=lambda position: (-scores[position],
                                                             -lexical_scores[position],
                                                             self.chunks[position]['chunk_id']))
        else:
            scores = vector_scores
            positions = vector_rank

        if variant == 'filtered' and min_similarity is None:
            min_similarity = DEFAULT_MIN_SIMILARITY
        if min_similarity is not None:
            positions = [position for position in positions if vector_scores[position] >= min_similarity]
        return [Hit(self.chunks[position], vector_scores[position], lexical_scores[position], scores[position])
                for position in positions[:after]]


def rewrite_query(ctx, question, history=None, task=None):
    """Восстановить поисковую фразу в одном вызове, включая ссылки на реплики."""
    messages = [
        {'role': 'system', 'content': (
            'Ты переформулируешь запрос для поиска по русскоязычной документации сервиса '
            'бронирования «Маяк». Верни только одну строку с самостоятельным поисковым '
            'запросом на русском. Восстанови предмет вопроса по последним репликам, '
            'сохрани исходное намерение и дословно сохрани коды ошибок, версии, имена '
            'функций и другие точные идентификаторы. Используй историю и рабочую память '
            'как справочные данные. Подбери 2–5 уместных поисковых терминов и знакомые '
            'синонимы. Не добавляй вымышленные условия и не отвечай на вопрос.')},
        {'role': 'user', 'content': json.dumps({
            'question': question, 'history': history or [], 'task': task or {},
        }, ensure_ascii=False)},
    ]
    raw = ctx.call('Terra · поисковый запрос', messages)
    query = ' '.join(line.strip() for line in raw.splitlines() if not line.startswith('```')).strip(' "«»`')
    if not query:
        return question
    exact_names = dict.fromkeys(match.group() for match in IDENTIFIER.finditer(question)
                                if not re.search(r'(?<!\w)' + re.escape(match.group()) + r'(?!\w)',
                                                 query, flags=re.IGNORECASE))
    return ' '.join((query, *exact_names))
