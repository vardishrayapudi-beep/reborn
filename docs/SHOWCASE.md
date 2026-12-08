# REBORN showcase — Windows prototype

## Quick setup

Use your existing virtual environment and development branch.

    git pull origin vision/adaptive-perception
    .\.venv\Scripts\python.exe -m pytest -q

## Demo 1: local perception (no API key)

Open a non-private YouTube video in Chrome. Run:

    .\.venv\Scripts\python.exe tools/showcase.py --goal "Understand the current video page" --expect "Share" "Subscribe" --delay 10

Switch to Chrome during countdown and leave it foreground until the scan completes.
Return to the terminal to view results. If foreground selection fails, use the
existing uia_probe.py windows and probe --handle commands for reliable targeting.

## Demo 2: local fallback

    .\.venv\Scripts\python.exe tools/showcase.py --goal "Observe an inaccessible screen" --expect "ABSENT_DEMO_PHRASE" --local-fallback --delay 5

Close private content on all monitors first. This captures raw pixels in memory.
Optional --ocr-exe takes the trusted absolute Tesseract executable path; Tesseract
with English language data must be installed separately.

## Demo 3: optional AI reasoning preview

Add --cloud-preview to Demo 1 and type YES when asked. Requires GEMINI_API_KEY.
Selected UIA labels or OCR words and the goal are sent to Gemini; no screenshot
is sent by this command. Labels may still contain private information, so use
only disposable public content. This produces a suggestion, not an action.

## Demo 4: change monitoring

    .\.venv\Scripts\python.exe tools/watch_desktop.py --delay 5 --samples 10 --interval 1

Switch to Notepad and change the text. Report observed events honestly.

## Scope

New hybrid perception is read-only. The existing main.py agent is a separate
legacy screenshot-based prototype, sends all-monitor screenshots to Gemini,
and lacks comprehensive safety gates. Do not run unattended. The showcase
does not claim unified autonomous execution, visual object recognition or
production readiness. Verified baseline before OCR/showcase: 321 passing tests;
run the full suite for the current count.
