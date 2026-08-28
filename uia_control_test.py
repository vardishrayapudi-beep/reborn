from pywinauto import Desktop
import time

windows = Desktop(backend="uia").windows()

youtube = None

for window in windows:
    if "YouTube" in window.window_text() and "Chrome" in window.window_text():
        youtube = window
        break

if not youtube:
    print("YouTube window not found.")
    raise SystemExit

youtube.set_focus()

edit_controls = []

for control in youtube.descendants():
    try:
        if control.element_info.control_type == "Edit":
            edit_controls.append(control)
    except Exception:
        pass

print(f"Found {len(edit_controls)} Edit controls.")

for i, control in enumerate(edit_controls):
    try:
        print(i, control.window_text())
    except Exception:
        pass