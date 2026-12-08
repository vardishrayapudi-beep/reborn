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
AI preview sends selected labels to Gemini after confirmation; optional local
fallback captures all monitors. No OCR or legacy autonomous execution is wired
to this widget. Windows rendering and worker behaviour require live testing.
