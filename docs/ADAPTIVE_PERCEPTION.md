# Experimental adaptive and hybrid observer

Run on Windows with existing probe dependencies and pywin32.

    python tools/observe_desktop.py --delay 10 --expect "Share" "Subscribe"

Switch to the intended non-private window during the countdown. Foreground
metadata is read directly through Win32. A changed title causes a fresh scan,
while a changed handle or process discards the observation. The scan budget
is cooperative and COM calls may exceed it.

Optional local screenshot fallback:

    python tools/observe_desktop.py --delay 10 --expect "unique absent test phrase" --local-fallback

Only enable this on a non-private desktop: captures include all monitors and
may contain sensitive content. Images remain in memory, never uploaded or saved
by this diagnostic. A detected foreground change before or after capture
discards the image; this is not an atomic capture guarantee. A local screenshot
is raw pixels, not OCR or semantic interpretation. UIA sufficiency is heuristic.
The existing agent and WorldState contract are unchanged.

Run the complete pytest suite before merging.

## Unified local state

The diagnostic now consumes DesktopWorldState through DesktopPerception.
Structured UIA and screenshot fallback are mutually exclusive accepted modalities;
failed UIA content is not retained in fallback state. Unavailable states discard
window content. State is immutable and local, with no upload or persistence.
The legacy screenshot-required WorldState, Agent, Planner and GoalEvaluator are
unchanged. This is a migration boundary, not yet an autonomous agent integration.

## Bounded change monitoring

    python tools/watch_desktop.py --delay 5 --samples 10 --interval 1

Compare fresh states locally. Counts represent added/removed element signatures,
not stable element IDs: a changed label or rectangle can count as one removal
and one addition. Hierarchy/order changes also trigger events. Screenshot
comparison detects encoded-image differences, not semantic changes. Unavailable
observations reset the baseline. No raw content is printed by the monitor.
Polling does not eliminate scans or guarantee detection of transient changes.
Optional --local-fallback captures all monitors in memory; use a non-private
desktop. Ctrl+C stops polling (individual COM calls may block). No agent wiring.

## Local visual text recognition (experimental)

Install Tesseract OCR for Windows separately from a trusted distribution, with
English language data. No new Python dependencies beyond Pillow are required.
Provide the actual absolute executable path; example:

    python tools/observe_desktop.py --delay 10 --expect "a visible test phrase" --local-fallback --ocr-exe "C:\Program Files\Tesseract-OCR\tesseract.exe"

OCR runs only on accepted screenshot fallback, never on a sufficient UIA state.
To force a fallback for testing, include a deliberately absent phrase as well.
Optional --ocr-region L T R B selects a rectangle in screenshot-relative pixels.
Recognized word rectangles map to virtual desktop coordinates using monitor origin.
The adapter pipes PNG/TSV via stdin/stdout; no image or OCR files are written by
REBORN. Results remain local and raw OCR text is not printed. Screen pixels can
contain secrets that UIA password redaction cannot protect; use a disposable
non-private desktop on all monitors. OCR confidence is engine-reported, not a
calibrated probability. OCR is not object recognition, clickability detection,
or semantic understanding. The legacy agent remains unchanged.
