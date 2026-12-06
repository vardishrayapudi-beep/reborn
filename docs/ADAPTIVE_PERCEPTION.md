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
