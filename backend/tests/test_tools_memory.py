"""Memory connector: per-profile keyword search and save over memory_items."""
from agentos.catalog import MemorySaveArgs, MemorySearchArgs
from agentos.db import Database
from agentos.governance import Role
from agentos.profiles import ProfileStore
from agentos.tools.base import ToolContext
from agentos.tools.memory import MemoryTools


def setup() -> tuple[MemoryTools, ToolContext, ToolContext]:
    db = Database.in_memory()
    profiles = ProfileStore(db)
    maya, daniel = profiles.create("Maya", Role.ADMIN), profiles.create("Daniel", Role.MEMBER)
    return MemoryTools(db), ToolContext("r1", "S1", maya.profile_id), ToolContext("r2", "S1", daniel.profile_id)


def test_saved_items_are_found_by_keywords() -> None:
    tools, maya, _ = setup()
    tools.save(MemorySaveArgs(type="preference", content="Alex prefers morning meetings before 11:00"), maya)
    tools.save(MemorySaveArgs(type="team", content="Sam owns the Atlas launch checklist"), maya)

    result = tools.search(MemorySearchArgs(query="When does Alex like meetings?"), maya)

    assert [item["content"] for item in result.output] == ["Alex prefers morning meetings before 11:00"]


def test_memory_is_isolated_per_profile() -> None:
    tools, maya, daniel = setup()
    tools.save(MemorySaveArgs(type="preference", content="Alex prefers mornings"), maya)

    assert tools.search(MemorySearchArgs(query="Alex mornings"), daniel).output == []


def test_type_filter_and_saving_twice_does_not_duplicate() -> None:
    tools, maya, _ = setup()
    first = tools.save(MemorySaveArgs(type="project", content="Atlas launches on 15 January"), maya)
    second = tools.save(MemorySaveArgs(type="project", content="Atlas launches on 15 January"), maya)

    assert first.verified and second.output["item_id"] == first.output["item_id"]
    assert tools.search(MemorySearchArgs(query="Atlas launch", type="team"), maya).output == []
    assert len(tools.search(MemorySearchArgs(query="Atlas launch", type="project"), maya).output) == 1
