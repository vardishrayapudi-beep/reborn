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


from reborn.desktop.widget_backend import explicit_new, write_request, open_or_reuse


def test_reuse_and_aliases():
    assert app_request("open crome") == "chrome"
    assert app_request("open a new notepad") == "notepad"
    assert explicit_new("open a new notepad")
    calls = []
    result = open_or_reuse("notepad", approved=True, finder=lambda _: [42],
                           focus=lambda hwnd: hwnd == 42, launcher=lambda *a, **k: calls.append(a))
    assert result.status == "REUSED" and not calls
    result = open_or_reuse("notepad", approved=True, finder=lambda _: [42],
                           focus=lambda _: False, launcher=lambda *a, **k: calls.append(a))
    assert result.status == "RETRY" and not calls


def test_literal_and_new():
    assert write_request("write bla in notepad") == "bla"
    assert write_request("type hello") == "hello"
    calls = []
    assert open_or_reuse("notepad", approved=True, new=True, finder=lambda _: [42],
                         launcher=lambda *a, **k: calls.append(a)).status == "LAUNCHED"
    assert len(calls) == 1
