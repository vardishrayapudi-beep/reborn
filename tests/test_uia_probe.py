import json
import pytest
from reborn.perception.uia_tree import Element, Window, WalkLimits, walk
from reborn.perception.probe_runner import ProbeError, run_probe, to_json


class Reader:
    def list_windows(self):
        return [Window("Demo secret title", "Demo", "demo.exe", 1)]
    def root(self, window):
        return 0
    def children(self, node):
        return [1, 2, 3] if node == 0 else []
    def describe(self, node):
        return [Element("Window", "Demo"), Element("Button", "Search", bounds=(-10, 0, 20, 30), offscreen=False),
                Element("Edit", "private password", "12345", password=True),
                Element("Text", "offscreen phrase", offscreen=True)][node]


def probe(expect):
    return run_probe(Reader(), "demo", expect, WalkLimits(), warmup=False)


def test_readable_and_private():
    report, snapshot = probe(["search"])
    assert report["verdict"] == "GOOD"
    assert report["positioned"] == 1
    redacted = to_json(report, snapshot)
    assert "secret title" not in redacted and "Search" not in redacted
    full = to_json(report, snapshot, True)
    assert "Search" in full and "12345" not in full and "private password" not in full


def test_offscreen_and_partial():
    assert probe(["offscreen phrase"])[0]["verdict"] == "POOR"
    assert probe(["search", "missing"])[0]["verdict"] == "PARTIAL"
    assert probe([])[0]["verdict"] == "UNASSESSED"


def test_limits():
    reader = Reader()
    window = reader.list_windows()[0]
    assert walk(reader, window, WalkLimits(2)).truncated
    assert walk(reader, window, WalkLimits(max_depth=0)).truncated
    with pytest.raises(ValueError):
        WalkLimits(time_budget=float("nan"))


def test_invalid_window():
    with pytest.raises(ProbeError):
        run_probe(Reader(), "no match", [], WalkLimits(), warmup=False)


def test_guarded_errors():
    class Broken(Reader):
        def describe(self, node):
            if node == 1:
                raise RuntimeError("private")
            return super().describe(node)
    report, snapshot = run_probe(Broken(), "demo", [], WalkLimits(), warmup=False)
    assert snapshot.errors == 1 and "private" not in to_json(report, snapshot)
