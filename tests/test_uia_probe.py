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


def test_parent_relationships_and_document_scope():
    class Browser(Reader):
        def children(self, node):
            return {0: [1, 2], 2: [3]}.get(node, [])
        def describe(self, node):
            return [Element("Window", "browser"), Element("Button", "Back"),
                    Element("Document", "page"), Element("Button", "Play", bounds=(0, 0, 20, 30), enabled=True, offscreen=False)][node]
    report, snapshot = run_probe(Browser(), "", ["play"], WalkLimits(), warmup=False, process="demo.exe", handle=1)
    assert snapshot.parents == (-1, 0, 0, 2)
    assert report["summary"]["scope"] == "document"
    assert report["summary"]["interactive_total"] == 1
    assert report["summary"]["interactive_positioned"] == 1
    assert json.loads(to_json(report, snapshot))["elements"][3]["parent"] == 2


def test_select_by_process_and_handle():
    assert run_probe(Reader(), "", ["Search"], WalkLimits(), warmup=False, process="DEMO.EXE")[0]["verdict"] == "GOOD"
    assert run_probe(Reader(), "", [], WalkLimits(), warmup=False, handle=1)[0]["verdict"] == "UNASSESSED"
    with pytest.raises(ProbeError):
        run_probe(Reader(), "", [], WalkLimits(), warmup=False, handle=2)


def test_diagnostics_and_whitespace():
    from reborn.perception.probe_analysis import diagnostics
    assert "accessibility" in diagnostics("Chrome_WidgetWin_1", {"document_count": 0, "interactive_total": 0, "interactive_positioned": 0}, 1, 1)[0]
    class TextReader(Reader):
        def describe(self, node):
            return Element("Text", "Hello   REBORN") if node == 1 else super().describe(node)
    assert run_probe(TextReader(), "demo", ["hello reborn"], WalkLimits(), warmup=False)[0]["verdict"] == "GOOD"


def test_unknown_sensitive_control_and_error_samples():
    class Unknown(Reader):
        def describe(self, node):
            if node == 1:
                return Element("ComboBox", "secret", "secret", password=None)
            if node == 2:
                raise RuntimeError("private exception message")
            return super().describe(node)
    report, snapshot = run_probe(Unknown(), "demo", [], WalkLimits(), warmup=False)
    assert "secret" not in to_json(report, snapshot, False)
    assert snapshot.elements[1][1].name == snapshot.elements[1][1].value == ""
    assert report["error_samples"] == ["describe: RuntimeError"]
    assert "private exception message" not in to_json(report, snapshot, True)


def test_cli_process_and_handle(tmp_path):
    from tools.uia_probe import main
    from io import StringIO
    out = StringIO()
    assert main(["windows"], reader=Reader(), out=out) == 0
    assert "handle=0x1" in out.getvalue()
    assert main(["probe", "--process", "demo.exe", "--handle", "0x1", "--expect", "Search",
                 "--no-warmup", "--out", str(tmp_path)], reader=Reader(), out=out) == 0
    assert len(list(tmp_path.glob("*.json"))) == 1
