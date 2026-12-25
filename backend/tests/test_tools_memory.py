"""Memory connector: per-profile keyword search and save over memory_items.

An agent's save is a suggestion until the person confirms it (W06), so these tests confirm before searching."""
from agentos.catalog import MemorySaveArgs, MemorySearchArgs
from agentos.db import Database
from agentos.governance import Role
from agentos.memory_store import SUGGESTED, MemoryStore
from agentos.profiles import ProfileStore
from agentos.tools.base import ToolContext
from agentos.tools.memory import MemoryTools


def setup() -> tuple[MemoryTools, ToolContext, ToolContext, MemoryStore]:
    db = Database.in_memory()
    profiles = ProfileStore(db)
    maya, daniel = profiles.create("Maya", Role.ADMIN), profiles.create("Daniel", Role.MEMBER)
    return (MemoryTools(db), ToolContext("r1", "S1", maya.profile_id), ToolContext("r2", "S1", daniel.profile_id),
            MemoryStore(db))


def confirm_all(store: MemoryStore, ctx: ToolContext) -> None:
    for item in store.list(ctx.profile_id, status=SUGGESTED):
        store.confirm(ctx.profile_id, item.item_id)


def test_saved_items_are_found_by_keywords_once_confirmed() -> None:
    tools, maya, _, store = setup()
    tools.save(MemorySaveArgs(type="preference", content="Alex prefers morning meetings before 11:00"), maya)
    tools.save(MemorySaveArgs(type="team", content="Sam owns the Atlas launch checklist"), maya)
    assert tools.search(MemorySearchArgs(query="When does Alex like meetings?"), maya).output == []  # suggestions
    confirm_all(store, maya)

    result = tools.search(MemorySearchArgs(query="When does Alex like meetings?"), maya)

    assert [item["content"] for item in result.output] == ["Alex prefers morning meetings before 11:00"]


def test_memory_is_isolated_per_profile() -> None:
    tools, maya, daniel, store = setup()
    tools.save(MemorySaveArgs(type="preference", content="Alex prefers mornings"), maya)
    confirm_all(store, maya)

    assert tools.search(MemorySearchArgs(query="Alex mornings"), daniel).output == []
    assert len(tools.search(MemorySearchArgs(query="Alex mornings"), maya).output) == 1


def test_type_filter_and_saving_twice_does_not_duplicate() -> None:
    tools, maya, _, store = setup()
    first = tools.save(MemorySaveArgs(type="project", content="Atlas launches on 15 January"), maya)
    second = tools.save(MemorySaveArgs(type="project", content="Atlas launches on 15 January"), maya)
    confirm_all(store, maya)

    assert first.verified and second.output["item_id"] == first.output["item_id"]
    assert tools.search(MemorySearchArgs(query="Atlas launch", type="team"), maya).output == []
    assert len(tools.search(MemorySearchArgs(query="Atlas launch", type="project"), maya).output) == 1
