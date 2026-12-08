# REBORN

**Goal-driven desktop automation for Windows**

[![Python](https://img.shields.io/badge/Python-3.11%2B-blue)](https://www.python.org/) [![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-blue)](docs/ARCHITECTURE.md) [![Status](https://img.shields.io/badge/Status-Early%20prototype-orange)](docs/ARCHITECTURE.md)

An autonomous desktop AI agent for Windows. You give it a goal in plain
language ("Open Notepad"); it looks at your screen, decides the next
action, performs it with the mouse and keyboard, and repeats until the goal
is done.

> **Heads up:** REBORN controls your real mouse and keyboard, and it sends a
> **screenshot of your entire screen (all monitors) to the Gemini API on every
> cycle**. Close anything private before you run it. See [Safety](#safety).

## Experimental showcase

See [showcase instructions](docs/SHOWCASE.md) for the local UIA-first observer,
optional screenshot/OCR fallback, change monitoring and explicit opt-in
read-only AI reasoning preview. These modules do not execute desktop actions.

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

Before that loop starts, if your goal needs a specific app, REBORN first gets
it open (see [Getting the right app open](#getting-the-right-app-open)).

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
| App-opening step | `REBORN_STRATEGIES=off` (or `0`/`false`/`no`) skips it | on |
| Known apps | `~/.reborn/targets.json` (optional, see below) | none |
| Learned route results | written automatically | `~/.reborn/strategy_outcomes.jsonl` |
| Log file | written automatically | `~/.reborn/reborn.log` |
| Memory file | written automatically | `~/.reborn/memory.jsonl` |

Model, cycle limit, retry counts and backoff are set in `build_agent()` in
`main.py`.

## Safety

- **Emergency stop:** move the mouse to the **top-left corner** of the screen
  (PyAutoGUI's fail-safe) or press **Ctrl+C** in the terminal.
- **Only allowlisted apps can be launched.** The app name comes from an AI
  that is reading your screen, so it is never run as a shell command. By
  default it may open Notepad, Calculator, Paint and File Explorer, plus any
  app in your `targets.json` that has an `executable`. Anything else
  (including `cmd`, `powershell`, or text like `notepad & del x`) is rejected
  before anything starts.
- **Installing software always asks you first.** The prompt shows the exact
  package id, and anything other than `y` means no.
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

## Getting the right app open

When your goal needs one specific app ("Play music on Spotify"), REBORN tries
routes in the best order before the main loop starts:

1. **Reuse** a window that is already open.
2. **Launch** the installed app.
3. **Web version** in your browser (if the app has a `web_url`).
4. **Install** it with winget (if it has a `winget_id`, and only after you
   type `y`).

It ranks the routes with a small simulation, checks after every attempt that
the app's window really appeared, and learns from past results. Routes that
cannot work are never offered: an app that is not launchable gets no launch
route and no install route.

The AI may only *name* the app. Web addresses, package ids and executables
come from your own `~/.reborn/targets.json`, so the AI cannot choose what gets
opened or installed. Example (keys are app names, case-insensitive):

```json
{
  "spotify": {
    "app_name": "Spotify",
    "web_url": "https://open.spotify.com",
    "winget_id": "Spotify.Spotify",
    "window_hint": "Spotify",
    "executable": "C:\\Users\\you\\AppData\\Roaming\\Spotify\\Spotify.exe"
  }
}
```

Find package ids with `winget search <name>`. `window_hint` (at least 3
characters) is the text the app's window shows; `executable` is a bare
`*.exe` name or an absolute path. Invalid entries are skipped with a warning.
Turn the whole step off with `REBORN_STRATEGIES=off`.

## Project layout

```
main.py                     entry point: builds the agent and runs one goal
tools/
  simulate_strategies.py    offline experiments on route selection
  uia_probe.py              read-only UI Automation probe (needs reborn/perception)
reborn/
  cli.py                    turns command-line arguments into a Goal
  domain/                   plain data: Goal, Action, WorldState, MemoryRecord,
                            Target, Strategy, and input validation
  services/
    agent.py                the loop, retries, recovery, cycle limit
    perception.py           screenshot + active window (Windows only)
    goal_evaluator.py       "is the goal complete?"
    planner.py              "what is the next action?"
    executor.py             performs actions (pyautogui)
    app_allowlist.py        which apps may be launched
    target_resolver.py      names the app a goal needs; trusted targets registry
    strategy_engine.py      tries routes to get the app open, verifies each
    strategy_selector.py    picks the next route (with strategy_simulator.py)
    strategy_catalog.py     builds the routes for one app
    strategy_stats.py       learns route success rates from past runs
    confirmation.py         asks you before anything irreversible
    gemini_reasoning_client.py       Gemini API (used by main.py)
    anthropic_reasoning_client.py    optional alternative backend
    memory.py, json_memory_store.py, memory_store.py, memory_formatting.py
tests/                      mirrors reborn/
```

To use the Anthropic backend instead of Gemini, install the optional
dependency (`pip install -e ".[anthropic]"`), set `ANTHROPIC_API_KEY`, and swap
`GeminiReasoningClient` for `AnthropicReasoningClient` in `build_agent()`.

## Experimental read-only UI Automation probe

The probe reads one selected Windows accessibility tree locally. It does not send screenshots or text to an AI, or click, type, focus, or install anything.

```powershell
pip install pywinauto psutil
python tools/uia_probe.py windows
python tools/uia_probe.py probe --title "Notepad" --expect "REBORN test" --no-warmup
python -m pytest tests/test_uia_probe.py -q
```

Open a disposable Notepad document and type the expected phrase yourself before probing. The JSON under `probe_output/` omits names, values, automation IDs, window titles and expected phrases by default. Keep `--include-text` off for private applications; the terminal report itself includes the selected title and your expected phrases. Password fields are suppressed on a best-effort basis using provider metadata. Off-screen flags and bounding rectangles are accessibility-provider reports, not proof that a control is visible or clickable. GOOD means the supplied test phrases were found, not that the entire UI is accessible. The traversal has element/depth limits and a cooperative time budget, not a hard timeout for a blocked Windows COM call.

Window enumeration and Notepad phrase recognition were validated on Windows by the project user with the previous probe version. The merged diagnostics and browser coverage require fresh validation. The normal agent continues to use screenshot perception.

When a video title does not contain YouTube, use `python tools/uia_probe.py windows` and select the browser using `--handle 0x...` (replace with the listed handle), or `--process chrome.exe --pick N` (replace N with the matching window index). Process matching is exact, and a process alone does not identify a specific browser tab. The probe never changes tabs or brings windows forward. The report includes parent-child indices, document scope, control counts, named-element coverage and cold/warm diagnostics. See [UIA validation guide](docs/UIA_PROBE.md).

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
- "Is the app open?" is a heuristic on the active window's title and process
  name. It ignores terminal windows and needs a whole-word match, but an
  editor showing a file called `notepad.py` can still look like Notepad.
- Apps outside the built-in four need an entry with an `executable` in
  `targets.json` before REBORN can launch or install them.
- If Gemini's free tier rate-limits you, runs will retry with backoff
  (1s, 2s, ...) and then fail after 3 consecutive errors.
