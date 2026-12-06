from reborn.perception.adaptive import observe_foreground, content_matches
from reborn.perception.uia_tree import Element, Window, Snapshot


class Fake:
    def __init__(self, warm=True, change=False):
        self.window = Window("Secret phrase", "Chrome_WidgetWin_1", "chrome.exe", 1)
        self.scans = 0
        self.warm = warm
        self.change = change

    def foreground_window(self):
        if self.change and self.scans:
            return Window("Other", "Other", "other.exe", 2)
        return self.window

    def root(self, window):
        self.scans += 1
        return 0

    def children(self, node):
        if node == 0 and self.warm and self.scans >= 2:
            return [1]
        if node == 1:
            return [2]
        return []

    def describe(self, node):
        return [Element("Window", "Secret phrase", offscreen=False),
                Element("Document", "Page", offscreen=False),
                Element("Text", "Hello REBORN", offscreen=False)][node]


def test_lazy_tree():
    result = observe_foreground(Fake(), phrases=("Hello REBORN",), pause=lambda _: None)
    assert result.status == "uia_candidate" and result.attempts == 2


def test_insufficient_tree():
    result = observe_foreground(Fake(warm=False), pause=lambda _: None)
    assert result.status == "fallback_recommended" and result.attempts == 3
    assert "document_missing" in result.reasons


def test_foreground_changed():
    result = observe_foreground(Fake(change=True), pause=lambda _: None)
    assert result.status == "unstable" and result.snapshot is None


def test_title_not_content():
    s = Snapshot(((0, Element("Window", "secret phrase", offscreen=False)),
                  (1, Element("TabItem", "secret phrase", offscreen=False)),
                  (1, Element("Text", "secret phrase", offscreen=True))), 0, False, 0)
    assert content_matches(s, ("secret phrase",)) == (False,)


def test_no_window():
    class Empty(Fake):
        def foreground_window(self):
            return None
    assert observe_foreground(Empty()).status == "unavailable"


def test_total_budget():
    ticks = iter([0, 0, 7, 7])
    result = observe_foreground(Fake(), budget=6, clock=lambda: next(ticks), pause=lambda _: None)
    assert result.status == "fallback_recommended" and "budget_exhausted" in result.reasons
