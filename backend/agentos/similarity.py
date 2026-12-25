"""Text similarity shared by memory de-duplication, recurring-goal detection and plan reuse.

Uses the local embedding model when it is available (cosine similarity) and keyword overlap (Jaccard) otherwise, so
every feature keeps working without the model. Embeddings are cached per instance; nothing leaves the PC.
"""
from __future__ import annotations

import math
import re

from agentos.embeddings import Embedder

WORD = re.compile(r"[\w:]{3,}", re.UNICODE)
STOPWORDS = frozenset({"the", "and", "for", "with", "that", "this", "what", "when", "where", "which", "who", "does",
                       "did", "are", "was", "were", "has", "have", "how", "about", "from", "into", "our", "your",
                       "you", "can", "will", "would", "should", "like", "any", "all", "out", "get", "please"})


def normalise(text: str) -> str:
    return " ".join(text.lower().split())


def word_set(text: str) -> frozenset[str]:
    return frozenset(w.lower() for w in WORD.findall(text) if w.lower() not in STOPWORDS)


def jaccard(a: str, b: str) -> float:
    left, right = word_set(a), word_set(b)
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def cosine(u: list[float], v: list[float]) -> float:
    dot = sum(x * y for x, y in zip(u, v, strict=False))
    norm = math.sqrt(sum(x * x for x in u)) * math.sqrt(sum(y * y for y in v))
    return dot / norm if norm else 0.0


class Similarity:
    """Scores how alike two texts are, in [0, 1]. semantic tells which method answered."""

    def __init__(self, embedder: Embedder | None, *, semantic_threshold: float, keyword_threshold: float) -> None:
        self._embedder = embedder
        self._cache: dict[str, list[float]] = {}
        self.semantic_threshold = semantic_threshold
        self.keyword_threshold = keyword_threshold
        self.semantic = embedder is not None

    def _vector(self, text: str) -> list[float] | None:
        if self._embedder is None or not self.semantic:
            return None
        key = normalise(text)
        if key not in self._cache:
            try:
                self._cache[key] = list(self._embedder.embed(text))
            except Exception:  # model missing or offline: fall back to keywords for the rest of this pass
                self.semantic = False
                return None
        return self._cache[key]

    def alike(self, a: str, b: str) -> bool:
        if normalise(a) == normalise(b):
            return True
        left, right = self._vector(a), self._vector(b)
        if left is not None and right is not None:
            return cosine(left, right) >= self.semantic_threshold
        return jaccard(a, b) >= self.keyword_threshold
