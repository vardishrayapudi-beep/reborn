# Adaptive perception (experimental)

Run on Windows with existing probe dependencies and pywin32:
    
    python tools/observe_desktop.py --delay 5 --expect "Share" "Subscribe"

Switch to the intended non-private window during the countdown. The observer
checks the foreground identity before accepting a scan, retries insufficient
accessibility up to three times, and returns a heuristic UIA candidate or a
fallback recommendation. The six-second budget is cooperative; COM calls
can block beyond it. Title and tab matches alone do not establish content.
No screenshot is captured or sent. Existing agent behavior is unchanged.
Run pytest tests/test_adaptive_perception.py and the full suite before merging.
