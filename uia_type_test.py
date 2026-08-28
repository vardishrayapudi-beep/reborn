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

if edit_controls:
    address_bar = edit_controls[0]

    print("Focusing address bar...")
    address_bar.set_focus()

    print("Selecting existing text...")
    address_bar.type_keys("^a")

    print("Typing Google...")
    address_bar.type_keys("https://www.google.com", with_spaces=True)

    print("Pressing Enter...")
    address_bar.type_keys("{ENTER}")

    print("Done!")

time.sleep(3)