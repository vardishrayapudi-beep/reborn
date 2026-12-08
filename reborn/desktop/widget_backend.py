"""Desktop widget backend: safe explicit app launches and read-only preview."""
import re
import os
from pathlib import Path
import subprocess
from dataclasses import dataclass

APPS = {"notepad": "notepad.exe", "calculator": "calc.exe", "paint": "mspaint.exe",
        "file explorer": "explorer.exe", "chrome": "chrome.exe"}


def app_request(goal):
    match = re.fullmatch(r"\s*(?:open|launch|start)\s+(?:(?:a\s+)?new\s+)?(notepad|calculator|paint|file explorer|(?:google\s+)?chrome|crome)\s*[.!]?\s*",
                         goal, re.IGNORECASE)
    return {"crome":"chrome", "google chrome":"chrome"}.get(match.group(1).lower(), match.group(1).lower()) if match else None


def launch_app(name, *, approved=False, launcher=subprocess.Popen):
    if not approved or name not in APPS:
        return False
    executable = APPS[name]
    if name == "chrome" and os.name == "nt":
        candidates = [Path(os.environ[k]) / "Google/Chrome/Application/chrome.exe"
                      for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA") if os.environ.get(k)]
        executable = next((str(path) for path in candidates if path.is_file()), executable)
    launcher([executable], shell=False)
    return True


@dataclass(frozen=True)
class WidgetResult:
    text: str
    status: str = "READY"


def inspect_desktop(goal, *, cloud=False, fallback=False, observer=None, client=None):
    """Called on worker thread; no automatic action or model-driven execution."""
    from reborn.perception.preview import local_preview, reasoning_preview
    if observer is None:
        import pythoncom
        pythoncom.CoInitialize()
        try:
            from reborn.perception.uia_tree import PywinautoReader
            from reborn.perception.unified import DesktopPerception
            from reborn.perception.hybrid import capture_local
            observer = DesktopPerception(PywinautoReader(), capture_local if fallback else None)
            return inspect_desktop(goal, cloud=cloud, observer=observer, client=client)
        finally:
            pythoncom.CoUninitialize()
    state = observer.observe()
    if state.mode == "unavailable":
        return WidgetResult("No stable desktop observation. Try again with the target window active.", "RETRY")
    process = state.active_window.process_name if state.active_window else "unknown"
    count = len(state.accessibility.elements) if state.accessibility else 0
    lines = [f"Application: {process}", f"Perception: {state.mode} | {count} UI elements",
             f"Scans: {state.attempts} | {state.elapsed:.2f}s",
             local_preview(state).summary]
    if cloud:
        try:
            if client is None:
                from reborn.services.nemotron_reasoning_client import NemotronReasoningClient
                client = NemotronReasoningClient()
            report = reasoning_preview(goal, state, client, allow_cloud=True)
            lines.append(report.summary)
            if report.next_step:
                lines.append("Suggested action: " + report.next_step)
        except Exception:
            lines.append("AI service unavailable. Local observation completed.")
    else:
        lines.append("Local observation only. Enable AI preview for goal-specific suggestions.")
    return WidgetResult("\n".join(lines), "OBSERVED")


def explicit_new(goal):
    return bool(re.match(r"\s*(?:open|launch|start)\s+(?:a\s+)?new\s+", goal, re.I))


def write_request(goal):
    # Literal content only, not shell commands or generated instructions.
    match = re.fullmatch(r"\s*(?:write|type|append)\s+(.+?)(?:\s+(?:in|into)\s+(?:the\s+)?notepad)?\s*", goal, re.I | re.S)
    return match.group(1) if match else None


def find_windows(name):
    import win32gui
    import win32process
    import psutil
    names = {"notepad": {"notepad.exe"}, "chrome": {"chrome.exe"},
             "calculator": {"calculatorapp.exe", "calculator.exe", "calc.exe"},
             "paint": {"mspaint.exe", "paint.exe"}, "file explorer": {"explorer.exe"}}
    found = []
    def collect(hwnd, _):
        try:
            if not win32gui.IsWindowVisible(hwnd) or not win32gui.GetWindowText(hwnd):
                return
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            if psutil.Process(pid).name().lower() not in names[name]:
                return
            if name == "file explorer" and win32gui.GetClassName(hwnd) not in {"CabinetWClass", "ExploreWClass"}:
                return
            found.append(hwnd)
        except (psutil.Error, OSError):
            pass
    win32gui.EnumWindows(collect, None)
    return found


def focus_existing(hwnd):
    import win32gui
    import win32con
    if win32gui.IsIconic(hwnd):
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
    win32gui.SetForegroundWindow(hwnd)
    return win32gui.GetForegroundWindow() == hwnd


def open_or_reuse(name, *, approved=False, new=False, finder=find_windows,
                  focus=focus_existing, launcher=subprocess.Popen):
    if not approved or name not in APPS:
        return WidgetResult("Action not approved.", "CANCELLED")
    if not new:
        windows = finder(name)
        if windows:
            try:
                if focus(windows[0]):
                    return WidgetResult(f"Reused existing {name} window.", "REUSED")
            except Exception:
                pass
            return WidgetResult(f"{name} is already open. Select it manually; no duplicate launched.", "RETRY")
    launch_app(name, approved=True, launcher=launcher)
    return WidgetResult(f"Launch requested: {name}.", "LAUNCHED")


def append_notepad(text):
    """Use only one unambiguous, writable, non-password Notepad UIA editor.

    Never fall back to blind typing, clipboard changes or arbitrary shortcuts.
    """
    import win32gui
    from pywinauto import Desktop
    windows = find_windows("notepad")
    if not windows:
        return WidgetResult("Open Notepad first, then retry.", "RETRY")
    foreground = win32gui.GetForegroundWindow()
    if len(windows) > 1 and foreground not in windows:
        return WidgetResult("Multiple Notepad windows. Close extras or select the intended editor.", "RETRY")
    hwnd = foreground if foreground in windows else windows[0]
    try:
        if not focus_existing(hwnd):
            return WidgetResult("Could not focus Notepad. No text written.", "RETRY")
        root = Desktop(backend="uia").window(handle=hwnd).wrapper_object()
        editors = []
        for node in root.descendants():
            info = node.element_info
            if info.control_type not in {"Edit", "Document"}:
                continue
            try:
                if info.element.CurrentIsPassword or info.element.CurrentIsOffscreen or not info.enabled:
                    continue
                pattern = node.iface_value
                if not pattern.CurrentIsReadOnly:
                    editors.append(pattern)
            except Exception:
                continue
        if len(editors) != 1:
            return WidgetResult("No unique writable Notepad editor exposed by UIA. No text written.", "RETRY")
        editor = editors[0]
        old = editor.CurrentValue or ""
        desired = old + ("\n" if old and not old.endswith("\n") else "") + text
        if win32gui.GetForegroundWindow() != hwnd or (editor.CurrentValue or "") != old:
            return WidgetResult("Editor changed. No text written.", "RETRY")
        editor.SetValue(desired)
        actual = editor.CurrentValue or ""
        if actual.replace("\r\n", "\n") == desired.replace("\r\n", "\n"):
            return WidgetResult("Text appended and verified in existing Notepad. Not saved.", "COMPLETED")
        return WidgetResult("Write attempted but content could not be verified. Inspect Notepad.", "UNVERIFIED")
    except Exception:
        return WidgetResult("Notepad write could not be completed or verified. Inspect editor before retrying.", "RETRY")
