"""Pure UIA diagnostics adapted from the original probe package.

Document scope separates page content from browser chrome when exposed.
Rectangles are candidates for interaction, not proof of visibility or hit-testing.
"""
from collections import Counter

INTERACTIVE_TYPES = frozenset({
    "Button", "Hyperlink", "Edit", "ComboBox", "CheckBox", "RadioButton",
    "MenuItem", "TabItem", "ListItem", "TreeItem", "SplitButton", "Slider", "Spinner",
})
CONTENT_TYPES = INTERACTIVE_TYPES | {"Text", "DataItem", "Image", "Document"}


def normalize(text):
    return " ".join(text.split()).casefold()


def summarize(snapshot):
    elements = [element for _, element in snapshot.elements]
    flags = []
    for index, element in enumerate(elements):
        parent = snapshot.parents[index] if index < len(snapshot.parents) else -1
        flags.append(element.control_type == "Document" or
                     (0 <= parent < index and flags[parent]))
    documents = sum(e.control_type == "Document" for e in elements)
    scope = [e for e, flag in zip(elements, flags) if flag] if documents else elements
    interactive = [e for e in scope if e.control_type in INTERACTIVE_TYPES]
    positioned = sum(bool(e.bounds and e.bounds[2] > e.bounds[0] and
                          e.bounds[3] > e.bounds[1]) and e.offscreen is False and
                     e.enabled is True for e in interactive)
    return dict(
        by_type=dict(Counter(e.control_type for e in elements)),
        max_depth=max((depth for depth, _ in snapshot.elements), default=0),
        document_count=documents,
        scope="document" if documents else "window",
        scope_total=len(scope),
        named_ratio=sum(bool(e.name.strip()) for e in elements) / len(elements) if elements else 0,
        content_named=sum(e.control_type in CONTENT_TYPES and bool(e.name.strip()) for e in scope),
        interactive_total=len(interactive),
        interactive_named_ratio=sum(bool(e.name.strip()) for e in interactive) / len(interactive) if interactive else 0,
        interactive_positioned=positioned,
        offscreen_total=sum(e.offscreen is True for e in elements),
    )


def find_expected(snapshot, phrases):
    # Match individual fields, not strings accidentally joined across elements.
    fields = [(normalize(e.name), normalize(e.value)) for _, e in snapshot.elements
              if e.offscreen is not True]
    return [any(normalize(p) in name or normalize(p) in value for name, value in fields)
            for p in phrases]


def diagnostics(window_class, summary, cold_total, warm_total):
    notes = []
    if window_class.startswith("Chrome_WidgetWin") and not summary["document_count"]:
        notes.append("No Document node exposed; browser accessibility may be incomplete.")
    if summary["interactive_total"] and not summary["interactive_positioned"]:
        notes.append("No enabled interactive controls with confirmed on-screen bounds.")
    if cold_total > 0 and warm_total >= 1.5 * cold_total and warm_total - cold_total >= 50:
        notes.append(f"UIA tree grew {warm_total / cold_total:.1f}x after the initial scan.")
    return notes
