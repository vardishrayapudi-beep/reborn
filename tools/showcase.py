"""REBORN showcase: local desktop observation and optional read-only AI preview."""
import argparse
import sys
from pathlib import Path
from time import sleep

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from reborn.perception.uia_tree import PywinautoReader, enable_dpi_awareness
from reborn.perception.unified import DesktopPerception
from reborn.perception.hybrid import capture_local
from reborn.perception.visual import TesseractOCR, enrich_visual
from reborn.perception.preview import local_preview, reasoning_preview


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--goal", required=True)
    parser.add_argument("--expect", nargs="*", default=[])
    parser.add_argument("--delay", type=float, default=8)
    parser.add_argument("--local-fallback", action="store_true")
    parser.add_argument("--ocr-exe")
    parser.add_argument("--cloud-preview", action="store_true",
                        help="explicitly allow selected screen labels and goal to be sent to Gemini")
    args = parser.parse_args()
    if sys.platform != "win32" or not 0 <= args.delay <= 60:
        parser.error("Windows and a delay of 0–60 seconds required")
    if args.ocr_exe and not args.local_fallback:
        parser.error("--ocr-exe requires --local-fallback")
    try:
        engine = TesseractOCR(args.ocr_exe) if args.ocr_exe else None
    except ValueError as exc:
        parser.error(str(exc))
    if args.cloud_preview:
        print("Cloud preview sends selected screen labels and your goal to Gemini. No screenshots are sent.")
        if input("Use a disposable non-private screen. Type YES to continue: ").strip() != "YES":
            return 2
    print("\nREBORN | DESKTOP INTELLIGENCE PREVIEW")
    print("Read-only. No mouse or keyboard execution.")
    enable_dpi_awareness()
    observer = DesktopPerception(PywinautoReader(), capture_local if args.local_fallback else None)
    print(f"Switch to your test app within {args.delay:g} seconds.", flush=True)
    sleep(args.delay)
    state = observer.observe(phrases=tuple(args.expect))
    if engine is not None:
        state = enrich_visual(state, engine)
    print(f"PERCEPTION : {state.mode}")
    print(f"APPLICATION: {state.active_window.process_name if state.active_window else 'unavailable'}")
    print(f"SCANS      : {state.attempts}; counts={list(state.scan_counts)}")
    print(f"UIA TIME   : {state.elapsed:.3f}s")
    print(f"DIAGNOSTICS: {', '.join(state.reasons) or 'none'}")
    if state.accessibility is not None:
        print(f"UI ELEMENTS: {len(state.accessibility.elements)}")
    if state.screenshot is not None:
        print(f"SCREENSHOT : {state.screenshot.width}x{state.screenshot.height} (local only)")
    if state.visual is not None:
        print(f"OCR        : {state.visual.status}; {len(state.visual.words)} words")
    report = local_preview(state, args.expect)
    print(f"LOCAL      : {report.summary}")
    if args.cloud_preview and state.mode != "unavailable":
        try:
            from reborn.services.gemini_reasoning_client import GeminiConfig, GeminiReasoningClient
            client = GeminiReasoningClient(GeminiConfig())
            report = reasoning_preview(args.goal, state, client, allow_cloud=True)
            print(f"AI PREVIEW : {report.status}; {report.summary}")
            if report.next_step:
                print(f"SUGGESTION : {report.next_step}")
        except Exception:
            print("AI PREVIEW : unavailable; local observation still valid.")
    print("EXECUTION  : disabled")
    return 1 if state.mode == "unavailable" else 0


if __name__ == "__main__":
    raise SystemExit(main())
