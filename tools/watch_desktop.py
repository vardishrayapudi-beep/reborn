"""Bounded local desktop change monitor. Never executes actions or uploads data."""
import argparse
import sys
from pathlib import Path
from time import sleep

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from reborn.perception.changes import monitor
from reborn.perception.hybrid import capture_local
from reborn.perception.unified import DesktopPerception
from reborn.perception.uia_tree import PywinautoReader, enable_dpi_awareness


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--delay", type=float, default=5)
    parser.add_argument("--samples", type=int, default=10)
    parser.add_argument("--interval", type=float, default=1)
    parser.add_argument("--local-fallback", action="store_true",
                        help="opt in to full-screen memory-only captures")
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("Windows required")
    if not 0 <= args.delay <= 60 or not 1 <= args.samples <= 1000 or not 0.25 <= args.interval <= 60:
        parser.error("Invalid monitoring limits")
    enable_dpi_awareness()
    perception = DesktopPerception(PywinautoReader(), capture_local if args.local_fallback else None)
    print(f"Switch to a non-private window within {args.delay:g} seconds. Ctrl+C stops.", flush=True)
    sleep(args.delay)
    try:
        for i, event in enumerate(monitor(perception.observe, samples=args.samples,
                                          interval=args.interval), 1):
            print(f"{i}: {event.kind}; added signatures={event.added}; removed signatures={event.removed}; "
                  f"structure_changed={event.structure_changed}; title_changed={event.title_changed}", flush=True)
    except KeyboardInterrupt:
        print("Stopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
