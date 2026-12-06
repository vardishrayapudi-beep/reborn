"""Read-only adaptive foreground diagnostic. No screen data leaves the machine."""
import argparse
import sys
from pathlib import Path
from time import sleep

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from reborn.perception.adaptive import observe_foreground
from reborn.perception.uia_tree import PywinautoReader, enable_dpi_awareness


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--delay", type=float, default=5)
    parser.add_argument("--expect", nargs="*", default=[])
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("Windows required")
    if not 0 <= args.delay <= 60:
        parser.error("Delay must be 0–60 seconds")
    enable_dpi_awareness()
    reader = PywinautoReader()
    print(f"Switch to a non-private test window within {args.delay:g} seconds.", flush=True)
    sleep(args.delay)
    result = observe_foreground(reader, phrases=tuple(args.expect))
    print(f"Status: {result.status}; attempts: {result.attempts}; elapsed: {result.elapsed:.3f}s")
    print("Reasons: " + (", ".join(result.reasons) or "none"))
    if result.snapshot is not None:
        print(f"Elements: {len(result.snapshot.elements)}")
    return 0 if result.status == "uia_candidate" else 1


if __name__ == "__main__":
    raise SystemExit(main())
