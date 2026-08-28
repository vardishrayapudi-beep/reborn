from pywinauto import Desktop

windows = Desktop(backend="uia").windows()

for window in windows:
    try:
        print(f"\nWINDOW: {window.window_text()}")
        print(f"CLASS:  {window.class_name()}")

        for control in window.descendants():
            try:
                text = control.window_text()
                control_type = control.element_info.control_type

                if text:
                    print(f"  [{control_type}] {text}")

            except Exception:
                pass

    except Exception:
        pass