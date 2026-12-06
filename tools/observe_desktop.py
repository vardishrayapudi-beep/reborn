"""Read-only adaptive foreground diagnostic. No screen data leaves the machine."""
import argparse
import sys
from pathlib import Path
from time import sleep

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from reborn.perception.hybrid import capture_local
from reborn.perception.unified import DesktopPerception
from reborn.perception.uia_tree import PywinautoReader, enable_dpi_awareness


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--delay", type=float, default=5)
    parser.add_argument("--expect", nargs="*", default=[])
    parser.add_argument("--local-fallback", action="store_true", help="allow in-memory full-screen capture; no upload or save")
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("Windows required")
    if not 0 <= args.delay <= 60:
        parser.error("Delay must be 0–60 seconds")
    enable_dpi_awareness()
    reader = PywinautoReader()
    print(f"Switch to a non-private test window within {args.delay:g} seconds.", flush=True)
    sleep(args.delay)
    state = DesktopPerception(reader, capture_local if args.local_fallback else None).observe(
        phrases=tuple(args.expect))
    print(f"WorldState mode: {state.mode}; attempts: {state.attempts}; UIA elapsed: {state.elapsed:.3f}s")
    if state.active_window is not None:
        print(f"Process: {state.active_window.process_name}; handle: {state.window_handle:#x}")
        print(f"Window title (local): {state.active_window.title!r}")
    print(f"Elements per scan: {list(state.scan_counts)}")
    print("Reasons: " + (", ".join(state.reasons) or "none"))
    if state.accessibility is not None:
        print(f"Structured elements: {len(state.accessibility.elements)}")
    if state.screenshot is not None:
        print(f"Local screenshot: {state.screenshot.width}x{state.screenshot.height}; memory only")
    return 0 if state.mode in {"uia", "local_screenshot"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
