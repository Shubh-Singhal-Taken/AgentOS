"""One lazy CPU session shared by local profiles. Ordinary app use only opens an already downloaded model."""
from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Protocol


class Embedder(Protocol):
    def embed(self, text: str) -> list[float]: ...


class LocalEmbedder:
    def __init__(self) -> None:
        self._model = None
        self._lock = threading.Lock()

    def embed(self, text: str) -> list[float]:
        with self._lock:
            if self._model is None:
                cache = Path(os.environ.get("FASTEMBED_CACHE_PATH", r"D:\dev-cache\fastembed"))
                if not cache.is_dir():
                    raise FileNotFoundError("Embedding model cache is unavailable.")
                from fastembed import TextEmbedding

                self._model = TextEmbedding("sentence-transformers/all-MiniLM-L6-v2", threads=1,
                                            cache_dir=str(cache), local_files_only=True)
            return next(self._model.embed([text])).tolist()


LOCAL_MODEL = LocalEmbedder()
