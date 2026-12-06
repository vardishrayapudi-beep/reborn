"""Read-only Windows accessibility reader and bounded, platform-neutral tree walk."""
from dataclasses import dataclass
from math import isfinite
from time import monotonic
from typing import Any, Protocol


@dataclass(frozen=True)
class WalkLimits:
    max_elements: int = 4000
    max_depth: int = 40
    time_budget: float = 40.0

    def __post_init__(self):
        if self.max_elements < 1 or self.max_depth < 0 or not isfinite(self.time_budget) or self.time_budget <= 0:
            raise ValueError("Invalid walk limits")


@dataclass(frozen=True)
class Window:
    title: str
    class_name: str
    process_name: str
    handle: int
    process_id: int | None = None


@dataclass(frozen=True)
class Element:
    control_type: str = ""
    name: str = ""
    value: str = ""
    automation_id: str = ""
    bounds: tuple[int, int, int, int] | None = None
    enabled: bool | None = None
    offscreen: bool | None = None
    password: bool | None = None


@dataclass(frozen=True)
class Snapshot:
    elements: tuple[tuple[int, Element], ...]
    errors: int
    truncated: bool
    seconds: float
    parents: tuple[int, ...] = ()
    error_samples: tuple[str, ...] = ()


class TreeReader(Protocol):
    def list_windows(self) -> list[Window]: ...
    def root(self, window: Window) -> Any: ...
    def children(self, node: Any) -> Any: ...
    def describe(self, node: Any) -> Element: ...


def walk(reader: TreeReader, window: Window, limits: WalkLimits) -> Snapshot:
    start = monotonic()
    stack = [(0, -1, iter((reader.root(window),)))]
    parents = []
    samples = []

    def record_error(label, exc):
        sample = f"{label}: {type(exc).__name__}"
        if sample not in samples and len(samples) < 8:
            samples.append(sample)
    rows = []
    errors = 0
    truncated = False
    while stack:
        if monotonic() - start >= limits.time_budget:
            truncated = True
            break
        depth, parent, nodes = stack[-1]
        try:
            node = next(nodes)
        except StopIteration:
            stack.pop()
            continue
        except Exception as exc:
            errors += 1
            record_error("children iteration", exc)
            stack.pop()
            continue
        if len(rows) >= limits.max_elements:
            truncated = True
            break
        try:
            element = reader.describe(node)
        except Exception as exc:
            errors += 1
            record_error("describe", exc)
            element = Element()
        # Never retain password or uncertain edit-field contents.
        if element.password is not False:
            from dataclasses import replace
            element = replace(element, value="", name="" if element.password is True or element.control_type in {"Edit", "Document", "ComboBox"} else element.name)
        index = len(rows)
        rows.append((depth, element))
        parents.append(parent)
        try:
            children = iter(reader.children(node))
            if depth < limits.max_depth:
                stack.append((depth + 1, index, children))
            elif next(children, None) is not None:
                truncated = True
        except Exception as exc:
            errors += 1
            record_error("children", exc)
    return Snapshot(tuple(rows), errors, truncated, monotonic() - start, tuple(parents), tuple(samples))


def enable_dpi_awareness() -> str:
    """Best effort; run before UIA initialization. No input actions."""
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        pass
    try:
        user32 = ctypes.windll.user32
        return f"virtual screen {user32.GetSystemMetrics(78)}x{user32.GetSystemMetrics(79)}"
    except (AttributeError, OSError):
        return "unknown"


class PywinautoReader:
    def __init__(self):
        from pywinauto import Desktop
        self._desktop = Desktop(backend="uia")

    def list_windows(self) -> list[Window]:
        import psutil
        result = []
        for wrapper in self._desktop.windows(visible_only=True):
            try:
                info = wrapper.element_info
                try:
                    process = psutil.Process(info.process_id).name()
                except (psutil.Error, OSError):
                    process = ""
                result.append(Window(info.name or "", info.class_name or "", process, int(info.handle)))
            except Exception:
                continue
        return result

    def foreground_window(self) -> Window | None:
        import win32gui
        import win32process
        import psutil
        try:
            handle = win32gui.GetForegroundWindow()
            if not handle:
                return None
            _, pid = win32process.GetWindowThreadProcessId(handle)
            window = Window(win32gui.GetWindowText(handle), win32gui.GetClassName(handle),
                            psutil.Process(pid).name(), handle, pid)
            return window if win32gui.GetForegroundWindow() == handle else None
        except Exception:
            return None

    def root(self, window: Window):
        return self._desktop.window(handle=window.handle).wrapper_object()

    def children(self, node):
        return node.children()

    def describe(self, node) -> Element:
        info = node.element_info
        control = info.control_type or ""
        try:
            password = bool(info.element.CurrentIsPassword)
        except Exception:
            password = None
        name = "" if password is True or (password is None and control in {"Edit", "Document", "ComboBox"}) else (info.name or "")
        value = ""
        if password is False and control in {"Edit", "Document", "ComboBox", "Hyperlink"}:
            try:
                value = node.iface_value.CurrentValue or ""
            except Exception:
                pass
        try:
            rect = info.rectangle
            bounds = (rect.left, rect.top, rect.right, rect.bottom)
        except Exception:
            bounds = None
        try:
            offscreen = bool(info.element.CurrentIsOffscreen)
        except Exception:
            offscreen = None
        try:
            enabled = bool(info.enabled)
        except Exception:
            enabled = None
        return Element(control, name, value, info.automation_id or "", bounds, enabled, offscreen, password)
