"""Базовый векторный поиск по индексам Дня 21."""

from dataclasses import dataclass

from Lab21.app.indexing import embed, load_index


@dataclass(frozen=True)
class Hit:
    chunk: dict
    vector_score: float
    lexical_score: float
    score: float


class VectorIndex:
    def __init__(self, index_path):
        index = load_index(index_path)
        self.strategy = index['strategy']
        self.embedding = index['embedding']
        self.chunks = index['chunks']
        self.vectors = [chunk['embedding'] for chunk in self.chunks]

    def _vector_scores(self, query):
        query_vector = embed(query, self.embedding)
        return [
            sum(weight * vector.get(dimension, 0.0)
                for dimension, weight in query_vector.items())
            for vector in self.vectors
        ]

    def _rank(self, scores, limit):
        positions = (position for position, score in enumerate(scores) if score > 0)
        return sorted(
            positions,
            key=lambda position: (-scores[position], self.chunks[position]['chunk_id']),
        )[:limit]

    def search(self, query, before=10, after=4):
        if not 1 <= after <= before:
            raise ValueError('Требуется 1 ≤ top-K после поиска ≤ top-K до поиска.')
        scores = self._vector_scores(query)
        return [
            Hit(self.chunks[position], scores[position], 0.0, scores[position])
            for position in self._rank(scores, before)[:after]
        ]
