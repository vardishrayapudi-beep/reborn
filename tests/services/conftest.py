from datetime import datetime, timezone

from reborn.domain.world_state import ActiveWindow, Screenshot, WorldState


class FakeReasoningClient:
    """Test double for ReasoningClient. Records every call it receives."""

    def __init__(self, response: str):
        self.response = response
        self.calls: list[tuple[str, bytes | None]] = []

    def complete(self, prompt: str, image_bytes: bytes | None = None) -> str:
        self.calls.append((prompt, image_bytes))
        return self.response


def make_world_state() -> WorldState:
    return WorldState(
        captured_at=datetime.now(timezone.utc),
        screenshot=Screenshot(image_bytes=b"fake-bytes", width=100, height=100),
        active_window=ActiveWindow(title="Notepad", process_name="notepad.exe"),
    )
