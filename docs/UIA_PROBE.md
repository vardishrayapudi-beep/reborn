# UI Automation validation guide

Read-only diagnostics, adapted from the original uploaded UIA package. The current
agent is not yet connected to UIA. No model or API key is required for the probe.

## Windows setup

Use Python 3.11+ and a virtual environment.

```powershell
.\.venv\Scripts\python.exe -m pip install pywinauto psutil pytest
.\.venv\Scripts\python.exe -m pytest tests/test_uia_probe.py -v
.\.venv\Scripts\python.exe tools/uia_probe.py windows
```

Select a specific visible window with its handle (copy the actual hex value):

```powershell
.\.venv\Scripts\python.exe tools/uia_probe.py probe --handle 0x12345 --expect "Share" "Subscribe"
```

For Chrome, open the desired tab yourself, leave it visible, and replace the
expected phrases with text that you can actually see. Use `--process chrome.exe`
and optionally `--title` or `--pick` to narrow matches, or prefer the exact
handle. Handles can change when windows close. They do not identify tabs.

## Interpret results

GOOD: all supplied phrases found, no final traversal error or truncation.
PARTIAL: some phrases found, or all found in an incomplete traversal.
POOR: none found. UNASSESSED: no phrases supplied.

Document counts and document-scoped controls are clues about accessibility,
not proof that the page is completely visible. Some native applications also
expose Document controls. Off-screen flags do not detect occlusion. A usable
rectangle does not establish that a mouse click will succeed.
The time budget is cooperative; individual COM calls can block.

Default JSON omits titles, names, values, automation IDs and expected phrases.
Diagnostic messages include error types, not exception text. Do not probe
private windows or share reports with --include-text. Password redaction is
best effort and depends on provider metadata.

Test Notepad, Calculator, File Explorer, Chrome/YouTube, WhatsApp with a
non-private screen, ChatGPT and VS Code. Record the expected phrases, verdict,
element/document counts, time and errors. Browser support is not yet confirmed.
