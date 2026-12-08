from reborn.desktop.widget_backend import app_request, launch_app


def test_app_requests():
    assert app_request("Open Notepad") == "notepad"
    assert app_request("launch file explorer.") == "file explorer"
    assert app_request("Open Notepad and delete files") is None
    assert app_request("open powershell") is None


def test_explicit_launch_only():
    calls = []
    def launcher(*args, **kwargs):
        calls.append((args, kwargs))
    assert not launch_app("notepad", launcher=launcher)
    assert not launch_app("powershell", approved=True, launcher=launcher)
    assert launch_app("notepad", approved=True, launcher=launcher)
    assert calls == [((["notepad.exe"],), {"shell": False})]
