from datetime import datetime, timezone

from reborn.domain.memory_record import MemoryRecord
from reborn.services.json_memory_store import JsonMemoryStore


def make_record(**overrides) -> MemoryRecord:
    defaults = dict(
        goal_objective="Open Notepad",
        completed=True,
        reason="Notepad is open",
        cycles_run=2,
        actions_taken=("OpenAppAction(app_name='notepad.exe')",),
        created_at=datetime.now(timezone.utc),
    )
    defaults.update(overrides)
    return MemoryRecord(**defaults)


def test_load_all_returns_empty_list_when_file_does_not_exist(tmp_path):
    store = JsonMemoryStore(path=tmp_path / "nonexistent.jsonl")
    assert store.load_all() == []


def test_append_then_load_all_round_trips_a_record(tmp_path):
    store = JsonMemoryStore(path=tmp_path / "memory.jsonl")
    record = make_record()

    store.append(record)
    loaded = store.load_all()

    assert len(loaded) == 1
    assert loaded[0] == record


def test_append_creates_parent_directories(tmp_path):
    nested_path = tmp_path / "nested" / "dir" / "memory.jsonl"
    store = JsonMemoryStore(path=nested_path)

    store.append(make_record())

    assert nested_path.exists()


def test_multiple_appends_accumulate(tmp_path):
    store = JsonMemoryStore(path=tmp_path / "memory.jsonl")
    store.append(make_record(goal_objective="Open Notepad"))
    store.append(make_record(goal_objective="Open Chrome"))

    loaded = store.load_all()

    assert len(loaded) == 2
    assert {r.goal_objective for r in loaded} == {"Open Notepad", "Open Chrome"}


def test_persistence_across_separate_store_instances(tmp_path):
    """A fresh JsonMemoryStore instance pointed at the same file sees prior writes."""
    path = tmp_path / "memory.jsonl"
    JsonMemoryStore(path=path).append(make_record(goal_objective="Open Notepad"))

    second_instance = JsonMemoryStore(path=path)
    loaded = second_instance.load_all()

    assert len(loaded) == 1
    assert loaded[0].goal_objective == "Open Notepad"


def test_load_all_skips_malformed_lines_without_raising(tmp_path):
    path = tmp_path / "memory.jsonl"
    good_record = make_record(goal_objective="Open Notepad")
    JsonMemoryStore(path=path).append(good_record)

    # Corrupt the file: not valid JSON, and a JSON object missing required fields.
    with path.open("a", encoding="utf-8") as f:
        f.write("not valid json at all\n")
        f.write('{"goal_objective": "missing other fields"}\n')

    loaded = JsonMemoryStore(path=path).load_all()

    assert len(loaded) == 1
    assert loaded[0].goal_objective == "Open Notepad"


def test_load_all_skips_blank_lines(tmp_path):
    path = tmp_path / "memory.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    JsonMemoryStore(path=path).append(make_record())
    with path.open("a", encoding="utf-8") as f:
        f.write("\n\n")

    loaded = JsonMemoryStore(path=path).load_all()

    assert len(loaded) == 1


def test_actions_taken_round_trips_as_tuple(tmp_path):
    store = JsonMemoryStore(path=tmp_path / "memory.jsonl")
    record = make_record(actions_taken=("action one", "action two"))

    store.append(record)
    loaded = store.load_all()[0]

    assert loaded.actions_taken == ("action one", "action two")
    assert isinstance(loaded.actions_taken, tuple)


def test_corrupted_line_is_skipped_and_logged(tmp_path, caplog):
    path = tmp_path / "memory.jsonl"
    path.write_text("this is not json\n", encoding="utf-8")

    with caplog.at_level("WARNING", logger="reborn.services.json_memory_store"):
        records = JsonMemoryStore(path).load_all()

    assert records == []
    assert any("line 1" in r.getMessage() for r in caplog.records)
