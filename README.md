# REBORN

An autonomous desktop AI agent for Windows. You give it a goal in plain
language ("Open Notepad"); it looks at your screen, decides the next
action, performs it with the mouse and keyboard, and repeats until the goal
is done.

> **Heads up:** REBORN controls your real mouse and keyboard, and it sends a
> **screenshot of your entire screen (all monitors) to the Gemini API on every
> cycle**. Close anything private before you run it. See [Safety](#safety).

## How it works

Each cycle runs this loop:

```
Perception  ->  GoalEvaluator  ->  Planner  ->  Executor
(screenshot)    (is it done?)      (next action)  (do it)
      ^                                              |
      +----------------------------------------------+
```

- **Perception** captures the screen and the active window.
- **GoalEvaluator** asks Gemini whether the goal is already complete.
- **Planner** asks Gemini for exactly one next action: click, type, press a
  key, open an app, or wait.
- **Executor** performs that action.
- **Memory** stores a short record of each run (goal, outcome, actions) in
  `~/.reborn/memory.jsonl`; relevant past runs are shown to Gemini as context.

If a step fails (Gemini returns something unusable, or an action can't be
carried out), the failure is told to the Planner and it tries something else.
After 3 failures in a row the run stops. A run also stops after 25 cycles.

## Requirements

- Windows 10 or 11 (Perception uses `pywin32`)
- Python 3.11 or newer
- A Gemini API key from [Google AI Studio](https://aistudio.google.com/)

## Setup (Windows, PowerShell)

```powershell
git clone https://github.com/vardishrayapudi-beep/reborn.git
cd reborn

python -m venv .venv
.venv\Scripts\Activate.ps1

pip install -e .
```

Set your API key. For the current terminal only:

```powershell
$env:GEMINI_API_KEY = "your-key-here"
```

Or save it for future terminals (then close and reopen PowerShell):

```powershell
setx GEMINI_API_KEY "your-key-here"
```

Never commit your key to the repo. `.env` files are already in `.gitignore`.

## Usage

```powershell
python main.py "Open Notepad"
```

Quotes are optional (`python main.py Open Notepad` works too). With no
arguments, REBORN asks what to do:

```powershell
python main.py
```

The exit code is `0` on success, `1` if the run failed or gave up, and `2` if
no goal was given.

### Configuration

| Setting | How | Default |
| --- | --- | --- |
| Gemini API key | `GEMINI_API_KEY` environment variable | required |
| Log level | `REBORN_LOG_LEVEL` (`DEBUG`, `INFO`, `WARNING`, ...) | `INFO` |
| Log file | written automatically | `~/.reborn/reborn.log` |
| Memory file | written automatically | `~/.reborn/memory.jsonl` |

Model, cycle limit, retry counts and backoff are set in `build_agent()` in
`main.py`.

## Safety

- **Emergency stop:** move the mouse to the **top-left corner** of the screen
  (PyAutoGUI's fail-safe) or press **Ctrl+C** in the terminal.
- **Only allowlisted apps can be launched.** The app name comes from an AI
  that is reading your screen, so it is never run as a shell command. By
  default it may open Notepad, Calculator, Paint and File Explorer; anything
  else (including `cmd`, `powershell`, or text like `notepad & del x`) is
  rejected before anything starts.
- **The AI can still click and type anywhere.** Only app launching is
  restricted. Don't run REBORN unattended on a machine with sensitive
  sessions open.
- **Screenshots leave your computer** (sent to Gemini each cycle). They are
  not saved to disk by REBORN.

To allow more apps, pass your own list to the executor in `build_agent()`:

```python
executor=Executor(allowed_apps={
    "chrome": "chrome.exe",
    "notepad": "notepad.exe",
})
```

Passing `allowed_apps` replaces the default list, so include every app you
want.

## Architecture

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) ([PDF](docs/REBORN_Architecture.pdf)) for how
the agent is built today and the proposed hybrid perception design (Windows UI
Automation first, screenshot vision as fallback).

## Project layout

```
main.py                     entry point: builds the agent and runs one goal
reborn/
  cli.py                    turns command-line arguments into a Goal
  domain/                   plain data: Goal, Action, WorldState, MemoryRecord
  services/
    agent.py                the loop, retries, recovery, cycle limit
    perception.py           screenshot + active window (Windows only)
    goal_evaluator.py       "is the goal complete?"
    planner.py              "what is the next action?"
    executor.py             performs actions (pyautogui)
    app_allowlist.py        which apps may be launched
    gemini_reasoning_client.py       Gemini API (used by main.py)
    anthropic_reasoning_client.py    optional alternative backend
    memory.py, json_memory_store.py, memory_store.py, memory_formatting.py
tests/                      mirrors reborn/
```

To use the Anthropic backend instead of Gemini, install the optional
dependency (`pip install -e ".[anthropic]"`), set `ANTHROPIC_API_KEY`, and swap
`GeminiReasoningClient` for `AnthropicReasoningClient` in `build_agent()`.

## Tests

```powershell
pip install pytest
python -m pytest
```

Run the tests on Windows with the dependencies installed. The Perception tests
need `pywin32`, which only exists on Windows.

## Known limitations

- One action per cycle, so multi-step goals take several cycles.
- After launching an app the Executor waits a fixed 1.5 seconds; very slow
  apps may not be visible yet on the next look.
- Memory relevance is a simple word-overlap match, not semantic search.
- If Gemini's free tier rate-limits you, runs will retry with backoff
  (1s, 2s, ...) and then fail after 3 consecutive errors.
