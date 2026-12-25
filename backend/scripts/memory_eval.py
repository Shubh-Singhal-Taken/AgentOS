"""Memory retrieval quality and scale, on synthetic data. Run from backend: uv run python scripts/memory_eval.py

Seeds one profile with synthetic Project Atlas memories, asks paraphrased and literal questions whose correct item is
known, and reports hit@1, hit@3 and mean reciprocal rank for keyword-only search and for hybrid search with the local
embedding model (when its cache is present). Then measures search latency with 1,000 items. In-memory database only;
nothing is written to disk and no network is used.
"""
from __future__ import annotations

import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agentos.db import Database  # noqa: E402
from agentos.embeddings import LOCAL_MODEL  # noqa: E402
from agentos.governance import Role  # noqa: E402
from agentos.memory_store import MemoryStore  # noqa: E402
from agentos.profiles import ProfileStore  # noqa: E402

MEMORIES: dict[str, tuple[str, str]] = {
    "morning": ("preference", "Alex prefers Atlas meetings in the morning, before 11:00."),
    "channel": ("project", "The Atlas launch channel on Slack is #atlas-dev."),
    "pricing_owner": ("team", "Sam owns the Atlas pricing page."),
    "design_lead": ("team", "Priya is the design lead for Project Atlas."),
    "tier_b": ("project", "Atlas Tier B costs 12 dollars per seat per month."),
    "launch_date": ("project", "Project Atlas goes live on 14 March."),
    "standup": ("preference", "Daily standup for Atlas is at 9:30 on Google Meet."),
    "no_fridays": ("preference", "Never schedule Atlas reviews on Fridays."),
    "email_tone": ("preference", "Keep emails to the Atlas client short and formal."),
    "legal": ("team", "Dana from legal must approve any Atlas contract change."),
    "repo": ("project", "Atlas code lives in the GitHub repository example/atlas."),
    "budget": ("project", "The Atlas marketing budget for Q3 is 40,000 dollars."),
    "timezone": ("team", "Sam works from Berlin, in the Europe/Berlin time zone."),
    "summary_format": ("preference", "Summaries should be bullet points with at most five items."),
    "risk": ("project", "The main Atlas risk is the payment provider migration slipping."),
    "beta": ("project", "Forty customers are in the Atlas beta programme."),
}
QUERIES: tuple[tuple[str, str], ...] = (
    ("When does Alex like to meet?", "morning"),
    ("Which Slack channel do we use for the launch?", "channel"),
    ("Who is responsible for the pricing page?", "pricing_owner"),
    ("Who leads design?", "design_lead"),
    ("How much is the second pricing tier?", "tier_b"),
    ("What is the go-live date?", "launch_date"),
    ("What time is the daily sync?", "standup"),
    ("Which weekday should reviews avoid?", "no_fridays"),
    ("How should I write to the client?", "email_tone"),
    ("Who signs off contract changes?", "legal"),
    ("Where is the source code?", "repo"),
    ("How much money can marketing spend this quarter?", "budget"),
    ("Which city is Sam in?", "timezone"),
    ("How should summaries be formatted?", "summary_format"),
    ("What could delay the project?", "risk"),
    ("How many beta customers are there?", "beta"),
)
SCALE_ITEMS = 1_000


def seed(db: Database) -> tuple[str, dict[str, str]]:
    owner = ProfileStore(db).create("Evaluation", Role.MEMBER)
    store = MemoryStore(db)
    ids = {key: store.create(owner.profile_id, kind, text, "manual").item_id for key, (kind, text) in MEMORIES.items()}
    return owner.profile_id, ids


def quality(db: Database) -> dict[str, float | str]:
    profile, ids = seed(db)
    store = MemoryStore(db)
    hits1 = hits3 = 0
    reciprocal: list[float] = []
    mode = "keyword"
    for question, key in QUERIES:
        found, mode = store.search_with_mode(profile, question, limit=5)
        ranked = [item.item_id for item in found]
        rank = ranked.index(ids[key]) + 1 if ids[key] in ranked else None
        hits1 += rank == 1
        hits3 += rank is not None and rank <= 3
        reciprocal.append(1 / rank if rank else 0.0)
    total = len(QUERIES)
    return {"mode": mode, "queries": total, "hit@1": round(hits1 / total, 3), "hit@3": round(hits3 / total, 3),
            "mrr": round(statistics.mean(reciprocal), 3)}


def latency(db: Database) -> dict[str, float]:
    profile, _ = seed(db)
    store = MemoryStore(db)
    started = time.perf_counter()
    for n in range(SCALE_ITEMS - len(MEMORIES)):
        store.create(profile, "project", f"Synthetic note {n}: workstream {n % 37} milestone {n % 11} owner {n % 7}.",
                     "manual")
    insert_s = time.perf_counter() - started
    timings = []
    for question, _ in QUERIES:
        start = time.perf_counter()
        store.search(profile, question, limit=5)
        timings.append((time.perf_counter() - start) * 1000)
    return {"items": SCALE_ITEMS, "insert_seconds": round(insert_s, 2),
            "median_search_ms": round(statistics.median(timings), 1), "max_search_ms": round(max(timings), 1)}


def main() -> int:
    print("keyword-only:", quality(Database.in_memory()))  # no embedder: keyword scoring only
    print("keyword-only scale:", latency(Database.in_memory()))
    try:
        LOCAL_MODEL.embed("warm up")
    except Exception as exc:  # cache missing or model failed to load: report, do not fake a result
        print(f"hybrid: not measured, local embedding model unavailable ({type(exc).__name__})")
        return 0
    hybrid_db = Database.in_memory()
    hybrid_db.embedder = LOCAL_MODEL
    print("hybrid:", quality(hybrid_db))
    scale_db = Database.in_memory()
    scale_db.embedder = LOCAL_MODEL
    print("hybrid scale:", latency(scale_db))
    return 0


if __name__ == "__main__":
    sys.exit(main())
