# REBORN desktop widget

Run on Windows with Python Tkinter and existing REBORN dependencies:

    .\.venv\Scripts\python.exe tools/desktop_widget.py

Drag the small code button to reposition; click to expand; Esc or × collapses;
right-click the button and choose Exit to quit. The panel is always on top
while the process runs. It is not installed at startup.

Supported actual actions: explicit Open/Launch/Start Notepad, Calculator,
Paint or File Explorer, each with confirmation. Other goals trigger local
observation or optional AI suggestions, never arbitrary execution. For
observation the panel hides for four seconds; select a non-private target
application during that interval. It returns when the worker completes.
AI preview sends selected labels to NVIDIA Nemotron after confirmation; optional local
fallback captures all monitors. No OCR or legacy autonomous execution is wired
to this widget. Windows rendering and worker behaviour require live testing.

## Action update
Chrome (including crome alias) is supported. Open commands reuse existing
windows unless explicitly requesting a new window; a failed focus does not
launch duplicates. Write/type/append literal text targets an existing Notepad
editor only, with confirmation and UIA value verification. If the editor does
not expose a unique writable ValuePattern, the operation stops. No saving.
AI preview uses NVIDIA_API_KEY and defaults to nvidia/nemotron-3.5-bolt-e4b.
Legacy main.py and showcase CLI still use Gemini. No general autonomous execution.
