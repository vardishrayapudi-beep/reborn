"""
UIA readability probe: can the brain read what is on your screen?

READ-ONLY. It never clicks, types or changes anything.

    python tools/uia_probe.py windows
    python tools/uia_probe.py probe --title "YouTube" --expect "a video title you can see"
    python tools/uia_probe.py probe --title "WhatsApp" --expect "a contact name on screen"
    python tools/uia_probe.py probe --title "ChatGPT"  --expect "text of your last message"

Setup (Windows):  pip install pywinauto psutil

Privacy: the JSON it saves contains no on-screen text unless you pass
--include-text. Use a window that shows nothing private when probing chats.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import TextIO

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from reborn.perception.probe_runner import (  # noqa: E402
    ProbeError,
    default_output_path,
    format_report,
    run_probe,
    to_json,
)
from reborn.perception.uia_tree import (  # noqa: E402
    PywinautoReader,
    TreeReader,
    WalkLimits,
    enable_dpi_awareness,
)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Read-only UI Automation readability probe.")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("windows", help="list visible top-level windows and check the environment")

    probe = sub.add_parser("probe", help="walk one window's UIA tree and judge readability")
    probe.add_argument("--title", default="", help="part of the window title (case-insensitive)")
    probe.add_argument("--process", help="exact process name, e.g. chrome.exe")
    probe.add_argument("--handle", type=lambda v: int(v, 0), help="window handle from windows listing (hex or decimal)")
    probe.add_argument("--expect", nargs="*", default=[], metavar="PHRASE",
                       help="phrases you can SEE in that window; checks UIA exposes them")
    probe.add_argument("--pick", type=int, default=1, help="which match to use if several (1-based)")
    probe.add_argument("--max-elements", type=int, default=4000)
    probe.add_argument("--max-depth", type=int, default=40)
    probe.add_argument("--time-budget", type=float, default=40.0, help="seconds per pass")
    probe.add_argument("--no-warmup", action="store_true", help="skip the cold pass")
    probe.add_argument("--warmup-seconds", type=float, default=2.0)
    probe.add_argument("--include-text", action="store_true",
                       help="also save on-screen text in the JSON (may include private content)")
    probe.add_argument("--out", default="probe_output", help="directory for the JSON dump")
    return parser


def _require_windows_uia() -> None:
    if sys.platform != "win32":
        raise ProbeError("The probe reads Windows UI Automation, so it must run on Windows.")
    try:
        import pywinauto  # noqa: F401
    except ImportError:
        raise ProbeError("pywinauto is not installed. Run: pip install pywinauto psutil")


def _environment_lines(reader: TreeReader, environment: str) -> list[str]:
    lines = [f"python {sys.version.split()[0]} on {sys.platform}", f"screen: {environment}"]
    try:
        from importlib.metadata import version

        lines.append(f"pywinauto {version('pywinauto')}")
    except Exception:
        lines.append("pywinauto version unknown")
    return lines


def main(argv: list[str] | None = None, reader: TreeReader | None = None,
         out: TextIO | None = None) -> int:
    out = out or sys.stdout
    if hasattr(out, "reconfigure"):
        out.reconfigure(errors="replace")  # a cp1252 console must not crash on unusual titles
    args = _build_parser().parse_args(argv)

    environment = "n/a"
    try:
        if reader is None:
            _require_windows_uia()
            environment = enable_dpi_awareness()
            reader = PywinautoReader()

        if args.command == "windows":
            for line in _environment_lines(reader, environment):
                print(line, file=out)
            print("", file=out)
            for i, w in enumerate(reader.list_windows(), 1):
                print(f"{i:>3}. {w.title[:70]!r:<74} {w.class_name[:28]:<28} "
                      f"{w.process_name or '?'} handle={w.handle:#x}", file=out)
            return 0

        limits = WalkLimits(args.max_elements, args.max_depth, args.time_budget)
        report, final = run_probe(
            reader, args.title, args.expect, limits,
            warmup=not args.no_warmup, warmup_seconds=args.warmup_seconds,
            pick=args.pick, environment=environment, process=args.process, handle=args.handle,
        )
        path = default_output_path(Path(args.out), args.title)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(to_json(report, final, args.include_text), encoding="utf-8")
        print(format_report(report, path), file=out)
        return 0
    except (ProbeError, ValueError, OSError) as exc:
        print(f"probe: {exc}", file=out)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
