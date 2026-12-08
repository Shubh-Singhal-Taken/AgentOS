from agentos.db import Database
from agentos.governance import Role
from agentos.memory_store import MemoryStore
from agentos.profiles import ProfileStore


class Embedder:
    def embed(self, text: str) -> list[float]:
        if text == "unavailable":
            raise RuntimeError("offline")
        index = 0 if "morning" in text or "early" in text else 1
        return [float(i == index) for i in range(384)]


def test_paraphrases_use_profile_scoped_vectors_and_old_items_are_backfilled():
    db = Database.in_memory()
    profiles = ProfileStore(db)
    owner = profiles.create("Atlas", Role.ADMIN).profile_id
    other = profiles.create("Guest", Role.MEMBER).profile_id
    original = MemoryStore(db).create(owner, "team", "meetings in the morning", "manual")
    store = MemoryStore(db, embedder=Embedder())
    store.create(other, "team", "morning meetings", "manual")
    found, mode = store.search_with_mode(owner, "early calls")
    assert mode == "hybrid" and found == [original]
    store.update(owner, original.item_id, "team", "shipping price")
    assert store.search(owner, "early calls") == []
    assert store.delete(owner, original.item_id)
    assert db.query_one("SELECT 1 FROM memory_vectors WHERE item_id=?", (original.item_id,)) is None


def test_model_failure_preserves_keyword_search_and_reports_the_mode():
    db = Database.in_memory()
    owner = ProfileStore(db).create("Atlas", Role.ADMIN).profile_id
    store = MemoryStore(db, embedder=Embedder())
    original = store.create(owner, "team", "unavailable", "manual")
    assert store.search_with_mode(owner, "unavailable") == ([original], "keyword")


def test_local_model_is_opened_only_once_and_never_downloaded(monkeypatch):
    import sys
    from pathlib import Path
    from types import SimpleNamespace
    from agentos.embeddings import LocalEmbedder

    opened = []
    def model(*args, **kwargs):
        opened.append(kwargs)
        return SimpleNamespace(embed=lambda _: iter([SimpleNamespace(tolist=lambda: [1.0])]))
    monkeypatch.setitem(sys.modules, "fastembed", SimpleNamespace(TextEmbedding=model))
    monkeypatch.setenv("FASTEMBED_CACHE_PATH", str(Path.cwd()))
    embedder = LocalEmbedder()
    assert not opened
    assert embedder.embed("one") == embedder.embed("two") == [1.0]
    assert len(opened) == 1 and opened[0]["local_files_only"]
