"""
Desktop shell for the REBORN companion.

Technology choice, made explicit rather than assumed: pywebview
wrapping the plain HTML/CSS/JS in frontend/web/, not Electron, not
Tauri, not React+Vite.

Why: this repository is Python-first with zero existing Node.js
build tooling (no package.json anywhere in the project before this
phase). Electron bundles an entire Chromium + Node runtime per app —
enormous overhead for a widget this small. Tauri requires a Rust
toolchain the project has no other reason to depend on. React+Vite
would require introducing a full JS build pipeline (bundler, dev
server, transpilation) to render what is, by design, a handful of
static DOM elements with no component tree of any real complexity —
companion-state.mjs's plain state machine and app.js's plain event
wiring do not need a framework to stay manageable at this size.
pywebview needs none of that: it renders the existing plain
HTML/CSS/JS files directly in a native OS webview control, requires
only this one Python dependency, and — critically for the
"clean interface for connecting to the Python REBORN engine later"
requirement — it provides `js_api`, a direct Python<->JavaScript
bridge, out of the box. That bridge is exactly the future connection
point (see the Api class below and frontend/web/api.mjs's matching
comment).

This module only creates and shows the window. It does not import
anything from reborn.domain or reborn.services — the frontend must
not know about pywinauto, pyautogui, Planner, Agent, or
GoalEvaluator, per the architectural rule that the frontend is not
the agent. Wiring Api.submit_task to a real reborn.services.agent.Agent
instance is a deliberate future step, not done here — see
JOURNEY.md's Phase 8 entry for why.
"""

from pathlib import Path

import webview

WEB_DIR = Path(__file__).parent / "web"
INDEX_HTML = WEB_DIR / "index.html"

# Sized to fit the companion + open bubble together, not just the
# idle companion alone — the window does not dynamically resize when
# the bubble opens (a real native-window resize-on-content-change is
# meaningfully more complex than this MVP phase's scope), so it is
# sized for the larger of the two states up front. This is a
# deliberate simplification, not an oversight — see JOURNEY.md.
WINDOW_WIDTH = 280
WINDOW_HEIGHT = 260


class Api:
    """
    The Python-side half of the pywebview bridge, exposed to
    JavaScript as `window.pywebview.api.*`.

    submit_task currently mirrors frontend/web/api.mjs's mock exactly
    (log the command, return a fixed success payload) rather than
    calling into the real REBORN engine. The method signature and
    return shape are deliberately chosen to match what a real
    integration would need (a command string in, a
    dict with at least "ok" out), so that connecting the real engine
    later means replacing only this method's body — nothing about the
    frontend's call site or the Api class's shape needs to change.

    Not currently used by the frontend (frontend/web/api.mjs's mock
    is what actually runs in this phase — see that file's comment for
    why the JS side hasn't been switched over yet). This class exists
    now specifically so that switch-over is a small, well-defined
    change rather than something invented from scratch later.
    """

    def submit_task(self, command: str) -> dict:
        print(f"[REBORN companion] submit_task (mock): {command!r}")
        return {"ok": True, "command": command}


def main() -> None:
    api = Api()
    webview.create_window(
        "REBORN",
        url=str(INDEX_HTML),
        js_api=api,
        width=WINDOW_WIDTH,
        height=WINDOW_HEIGHT,
        resizable=False,
        frameless=True,
        easy_drag=True,  # lets the user drag the widget by its background — no titlebar exists to drag by otherwise
        transparent=True,
        on_top=True,  # honored on Windows, this project's actual target platform; see create_window's own docs
        background_color="#00000000",
    )
    webview.start()


if __name__ == "__main__":
    main()
