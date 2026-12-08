"""Desktop widget backend: safe explicit app launches and read-only preview."""
import re
import subprocess
from dataclasses import dataclass

APPS = {"notepad": "notepad.exe", "calculator": "calc.exe", "paint": "mspaint.exe",
        "file explorer": "explorer.exe"}


def app_request(goal):
    match = re.fullmatch(r"\s*(?:open|launch|start)\s+(notepad|calculator|paint|file explorer)\s*[.!]?\s*",
                         goal, re.IGNORECASE)
    return match.group(1).lower() if match else None


def launch_app(name, *, approved=False, launcher=subprocess.Popen):
    if not approved or name not in APPS:
        return False
    launcher([APPS[name]], shell=False)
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
                from reborn.services.gemini_reasoning_client import GeminiConfig, GeminiReasoningClient
                client = GeminiReasoningClient(GeminiConfig())
            report = reasoning_preview(goal, state, client, allow_cloud=True)
            lines.append(report.summary)
            if report.next_step:
                lines.append("Suggested action: " + report.next_step)
        except Exception:
            lines.append("AI service unavailable. Local observation completed.")
    else:
        lines.append("Local observation only. Enable AI preview for goal-specific suggestions.")
    return WidgetResult("\n".join(lines), "OBSERVED")
