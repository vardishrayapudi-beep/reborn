# REBORN — Engineering Journey

This is an engineering diary: what we tried, why, what happened, and
what we decided. Not a polished README. Entries are in chronological
order.

---

## Entry 1 — VLM perception is too slow for a continuous agent loop

**What we tried:** ran local vision-language models against a
full-screen screenshot on a 16 GB RAM Windows laptop with integrated
Intel UHD graphics, to see if a VLM could serve as the primary
perception mechanism for every agent cycle.

**Measured results:**

| Model | Parameters | Quantization | Result | Latency |
|---|---|---|---|---|
| Qwen2.5-VL 3B | 3B | — | correctly understood the screenshot | ~130.32 seconds |
| MiniCPM-V | ~7.6B | Q4_0 | correctly understood the screenshot | ~77.77 seconds |

**What we learned:** both models were *accurate* — they correctly
understood the screenshot content — but both were far too slow for a
loop that needs to observe, plan, and act repeatedly. 78-130 seconds
per perception cycle is not viable for an agent meant to interact
with a live desktop.

**Decision:** a VLM cannot be the primary perception mechanism. It
remains a candidate *fallback*, not the normal path.

---

## Entry 2 — Windows UI Automation proof of concept

**What we tried:** installed `pywinauto` (`python -m pip install
pywinauto`) and tested whether Windows UI Automation could observe
and control a real application (Chrome/YouTube) without any vision
model involved at all.

**What happened — all succeeded:**
- Found Chrome windows
- Activated a Chrome window
- Found a YouTube Chrome window
- Enumerated UI elements
- Found a Button named "Search"
- Invoked the Search button successfully
- Found Edit controls
- Identified the Chrome address bar
- Focused the address bar
- Selected existing text
- Typed a new URL
- Pressed Enter
- Successfully navigated

Accomplished entirely without a VLM, screenshot interpretation,
coordinate prediction, or visual grounding.

**Architectural decision:** this is the key breakthrough. REBORN
should use **hierarchical perception**: UI Automation as primary,
lightweight CV/OCR as secondary, VLM as an expensive last-resort
fallback — using the cheapest reliable mechanism capable of solving
the current situation, never defaulting to the most expensive one.

**Next step (at the time):** turn this proof of concept into a real
REBORN subsystem rather than throwaway scripts.

---

## Entry 3 — Semantic domain actions (Phase 2)

**What we tried:** added `ClickElementAction(element: str)` and
`TypeIntoElementAction(element: str, text: str)` to
`reborn/domain/action.py`, alongside the five existing
coordinate/keyboard-level actions (`ClickAction`, `TypeAction`,
`PressKeyAction`, `OpenAppAction`, `WaitAction`) — additive, nothing
removed.

**Why:** the existing `Action` model assumed the planner already knew
screen coordinates (`ClickAction(x, y)`). The UI Automation proof of
concept proved elements can be found and acted on *semantically*
("the Search button", "the address bar") — the domain model needed a
way to express that, independent of any automation framework.

**Constraint honored:** the domain layer imports nothing but
`dataclasses`. No `pywinauto`, no `pyautogui`, no Windows-specific
code — verified directly, not assumed.

**Result:** 28/28 domain tests passed (16 in `test_action.py`: 7
pre-existing + 9 new covering valid input, empty/whitespace-only
validation failures, and immutability for both new action types).

---

## Entry 4 — UIAutomationService (Phase 3)

**What we tried:** built `reborn/services/ui_automation.py` to
encapsulate `pywinauto` completely — no other module should ever need
to import it.

**Key design decisions:**
- **Lazy pywinauto import**, inside a default `desktop_factory`
  rather than at module scope. Confirmed directly on this
  development machine (Linux) that `from pywinauto import Desktop`
  raises `ImportError` (pywinauto's UIA backend depends on
  `comtypes`, Windows-only) — a module-level import would have made
  the entire file fail to *import* anywhere but Windows.
- **Dependency injection** (`desktop_factory`,
  `foreground_hwnd_provider`) so the service's real matching/dispatch
  logic can be exercised against plain fake objects in tests — no
  pywinauto installation, no Windows, no real desktop session
  required for the unit-test suite.
- **Structured matching, not `window_text() == target`.**
  `ElementQuery` holds `name` / `control_type` / `automation_id` /
  `class_name`, all optional but requiring at least one, combined
  with AND semantics. Explicitly tested against the exact scenario
  this exists for: two elements sharing the visible text "OK",
  disambiguated by adding `control_type`.
- **`find_element` vs `find_unique_element`:** `find_element` returns
  the first match (for callers who have already disambiguated via
  other criteria). `find_unique_element` — added when wiring Executor
  in the next phase — raises `AmbiguousElementError` if more than one
  descendant matches, rather than silently picking one. This is what
  Executor uses to resolve a bare element name from the planner,
  per the explicit requirement to "fail clearly rather than silently
  choosing an arbitrary element."
- **`find_active_window()`** resolves the OS foreground window (via
  the same `win32gui.GetForegroundWindow()` technique Perception
  already used) to a UI Automation handle, matched by `.handle`. This
  is how Executor acts on "whatever the user is currently looking
  at" without being told a window title.

**Result:** 35/35 unit tests passed against fakes
(`FakeDesktop`/`FakeControl` duck-typing pywinauto's real interface).
3 Windows-only integration tests added in a separate module
(`test_ui_automation_windows_integration.py`), marked
`windows_integration` and `skipif`-guarded on `sys.platform`,
exercising the real default pywinauto factory against whatever is
actually open — these skip cleanly on any non-Windows machine and are
excluded from a default `pytest` run.

---

## Entry 5 — WorldState becomes screenshot-optional (Phase 4/5)

**What we tried:** added `UIElementState` (a domain-layer,
framework-independent snapshot of an element's name/control_type/
automation_id/class_name) and an `ui_elements: tuple[UIElementState,
...]` field to `WorldState`. Changed `screenshot: Screenshot` from
required to `Screenshot | None = None`.

**Why `UIElementState` is a separate type from
`ui_automation.ElementInfo`** even though they have identical shape:
`WorldState` lives in the domain layer, which must never depend on
the services layer (and therefore never on pywinauto, even
transitively). Perception is responsible for translating
service-layer `ElementInfo` into domain-layer `UIElementState` when
it builds a `WorldState`.

**Why optional, not deleted:** structured UI Automation data is now
the primary source of desktop understanding — dramatically cheaper to
obtain than a VLM-interpreted screenshot (see Entry 1). A screenshot
may still be captured by default for fallback perception, debugging,
and future VLM use, but nothing in the domain layer may assume one is
always present. `ui_elements` defaults to an empty tuple — "no
structured state observed" — never a fabricated value standing in for
a real observation.

**Result:** 33/33 domain tests passed, including new coverage for a
`WorldState` built entirely from structured UI data with
`screenshot=None`.

---

## Entry 6 — Perception integrates UIAutomationService

**What we tried:** `Perception.observe()` now builds `ui_elements` by
asking an injected `UIAutomationService` to find the active window
(by title, already known from the existing win32gui-based active-
window detection) and enumerate its descendants, translating the
result into `UIElementState` tuples.

**Failure handling — three separate "fail soft, never fabricate"
paths, each tested:**
- No active window, or an empty/untitled window -> `ui_elements = ()`
  immediately, without even attempting UI Automation.
- `UIAutomationError` while resolving/enumerating the window ->
  `ui_elements = ()`.
- Screenshot capture failure -> `screenshot = None`. (Screenshot
  capture's own `_capture_screen()` method kept its original
  `RuntimeError`-wrapping contract unchanged; a new
  `_try_capture_screen()` wrapper is the only new thing, and it's
  where that failure now gets absorbed instead of propagating out of
  `observe()`.)

**Cross-platform import fix (small, in scope per the explicit
instruction to improve importability where practical without a
large refactor):** `import win32gui` / `import win32process` moved
from module scope into `_get_active_window()`'s existing try/except —
a pure import-location change. Confirmed this module now imports
cleanly on this (non-Windows) development machine, where it
previously failed at collection time.

**Testing consequence:** the old `patch("reborn.services.perception.
win32gui...")` approach no longer works once the import is
function-local — there's no module attribute left to patch. Tests now
inject fake `win32gui`/`win32process` modules directly into
`sys.modules` before calling into Perception, which is the correct
interception point for a lazy, function-local import.

**Result:** 7/7 perception tests passed, including new coverage for
the screenshot-optional path, the UI-Automation-failure path, and the
no-active-window path.

---

## Entry 7 — Executor gains semantic UI actions, and its own cross-platform import fix

**What we tried:** `Executor` now dispatches `ClickElementAction` and
`TypeIntoElementAction` by asking `UIAutomationService` for the
currently active window (`find_active_window()`, fresh every call —
never cached) and resolving the action's bare element name via
`find_unique_element()` — chosen deliberately over `find_element()`
so that an ambiguous name (two same-named controls) surfaces as
`AmbiguousElementError` rather than a silent, possibly-wrong choice.
`UIAutomationError` and its subtypes (`WindowNotFoundError`,
`ElementNotFoundError`, `AmbiguousElementError`) all propagate up
through `execute()`'s existing generic exception handler and get
wrapped into `ExecutionError`, consistent with how every other
execution failure in this class is already surfaced.

**Same cross-platform problem as Entry 6, same fix shape:**
confirmed directly on this machine that `import pyautogui` itself
raises `KeyError: 'DISPLAY'` (pyautogui transitively imports
`mouseinfo`, which tries to open a display at import time) — not a
hypothetical, an actual reproduced failure. Unlike `win32gui`
(function-local import was enough), pyautogui's existing tests
depended on `patch("reborn.services.executor.pyautogui.click")`,
which requires the name to be bound at module scope. Since that's
exactly the thing causing the import failure, the fix here is the
same *shape* of solution `UIAutomationService` already uses:
`pyautogui` obtained through an injectable, lazily-invoked
`pyautogui_factory`. Tests were rewritten to inject a `FakePyAutoGUI`
double instead of patching the real module — a bigger test rewrite
than Perception's, but explicitly authorized ("update executor
tests") and it leaves the module importable everywhere.

**Result:** 17/17 executor tests passed, including new coverage for
both semantic actions, ambiguity/not-found wrapping into
`ExecutionError`, the lazy/cached factory behavior, and an explicit
check that `TypeIntoElementAction` never presses Enter or any other
key — that remains a separate, planner-decided `PressKeyAction`.

---

## Entry 8 — Planner and GoalEvaluator learn the semantic action schema and stop requiring a screenshot

**What we tried:**
- `Planner._ACTION_BUILDERS` gained `CLICK_ELEMENT` and
  `TYPE_INTO_ELEMENT`, mapping directly to the two Phase 2 domain
  actions. The five existing action shapes are unchanged.
- Both `Planner._build_prompt` and `GoalEvaluator._build_prompt` now
  include a structured listing of `world_state.ui_elements` (via a
  new shared `format_ui_elements_for_prompt`, mirroring the existing
  `format_memories_for_prompt` pattern), and explicit text telling
  the model whether a screenshot was captured this cycle or whether
  it should rely on the structured elements above instead.
- `plan()` and `evaluate()` now pass `image_bytes=None` when
  `world_state.screenshot` is `None`, instead of unconditionally
  reading `.image_bytes` off a screenshot that might not exist.
- Planner's prompt explicitly tells the model to prefer
  `CLICK_ELEMENT`/`TYPE_INTO_ELEMENT` over coordinate-based actions
  whenever a suitable element is listed, falling back to coordinates
  only when nothing listed fits.

**Result:** 19/19 planner tests passed (10 pre-existing + 9 new,
covering both semantic actions, a missing-field validation failure,
UI elements appearing in the prompt, and the no-screenshot path with
`image_bytes=None` verified directly). 12/12 goal-evaluator tests
passed (9 pre-existing + 3 new, covering the no-screenshot path and
UI elements appearing in the evaluation prompt).

**Agent required zero changes** — confirmed by inspection that
`agent.py` never references `screenshot` or any `world_state.*`
field directly; its orchestration loop, retry policy, and cycle-
safety cap are completely decoupled from what `WorldState` contains.

---

## Entry 9 — Test configuration: registering `windows_integration`

**What we did:** added a `markers` entry for `windows_integration` to
`pyproject.toml`'s `[tool.pytest.ini_options]`, with `addopts = "-m
'not windows_integration'"` so a plain `pytest` invocation excludes
them by default. Also added `pywinauto; platform_system ==
'Windows'` to the project's dependencies, matching the existing
`pywin32; platform_system == 'Windows'` pattern.

**Verified directly, not assumed:**
- `pytest` (no args): **173 passed, 1 skipped, 3 deselected** — the 3
  deselected are exactly the windows_integration tests; the 1 skipped
  is a pre-existing, unrelated skip (`anthropic` optional dependency
  not installed in this environment).
- `pytest -m windows_integration`: selects exactly those 3 tests,
  which then skip individually via their own `skipif(sys.platform !=
  "win32")` guard, since this development environment is Linux.

This is the first time in the project's history that a plain
`pytest` run has passed cleanly on a non-Windows machine.

---

## Entry 10 — Simulated end-to-end pipeline test

**What we tried:** since no real Windows desktop is available in this
development environment, we could not perform the requested live
"open Google in Chrome against a real Chrome window" test. Instead,
`tests/services/test_end_to_end_simulation.py` wires together the
**real** `Agent`, `Perception`, `GoalEvaluator`, `Planner`, and
`Executor` — not fakes of those services — faking only the two
boundaries no unit test should reach across: the reasoning model and
the OS/UI Automation backend.

**What it demonstrated, with real production code on every other layer:**
- `Agent.run(Goal(objective="Open Google in Chrome"))` completes in
  exactly 2 cycles: evaluate (not yet complete) -> plan
  (`TYPE_INTO_ELEMENT` on the address bar) -> execute -> evaluate
  (complete).
- `screenshot` was `None` on every single `WorldState` produced during
  the run (screen capture was made to fail, simulating "no display"),
  and every reasoning-client call received `image_bytes=None` —
  concretely demonstrating the normal path needs no screenshot and
  therefore no VLM, end to end, not just at the unit level.
- The simulated Chrome window's title changed as a direct result of
  `Executor` calling `UIAutomationService.type_into()`, and that
  change was correctly picked up by the *next* `Perception.observe()`
  call and used by `GoalEvaluator` to correctly recognize completion —
  proving the full loop's data actually flows end-to-end, not just
  that each component works in isolation.

**This is explicitly not the real Windows test** — see the final
report for exactly what remains unverified as a result.

---

## Entry 11 — UI Automation performance

**Requested:** benchmark realistic UIA enumeration on Windows before
finalizing perception integration, since Chrome can expose a large
accessibility tree, and avoid blindly enumerating the entire tree
multiple times per agent cycle if avoidable.

**What we could actually do in this environment:** no real Windows
desktop is available here, so no live timing measurement of
`enumerate_elements()` against a real Chrome window was possible.
This is a real gap, not a rounding error — it's stated here plainly
rather than guessed at.

**What was done instead — design choices made without premature
optimization, per the explicit instruction to prioritize correctness
over micro-optimization:**
- `Perception.observe()` calls `find_window()` +
  `enumerate_elements()` **exactly once per cycle**, scoped to the
  active window only — never the full desktop, never called
  repeatedly within one cycle.
- No caching was introduced. A fresh enumeration happens every cycle,
  matching the existing "WorldState is never stale, never merged with
  a prior one" principle — correctness over speed, exactly as
  instructed.
- `enumerate_elements`/`find_element`/`find_unique_element` do not
  yet support narrowing a search (e.g. "only Button controls") before
  walking the tree — flagged here as the first thing to measure and
  likely optimize once real timing data exists, not implemented
  speculatively.

**Follow-up needed:** the very first thing to do on a real Windows
machine is `time` a call to `enumerate_elements()` against an actual
Chrome window with a nontrivial number of tabs/extensions open, to
find out whether this theoretical concern is a real one in practice.

---

## Entry 12 — Architectural conclusions

- The hierarchical perception decision from Entry 2 (UI Automation
  primary, OCR/CV secondary, VLM fallback) is now real code, not just
  a diagram: the entire semantic-action path (Planner -> Executor ->
  UIAutomationService) requires zero VLM calls, verified concretely
  in Entry 10's simulation.
- The lazy-import + dependency-injection pattern first established in
  `UIAutomationService` (Entry 4) turned out to be the right template
  for the exact same cross-platform problem in `Perception` (Entry 6)
  and `Executor` (Entry 7) — applying it consistently, rather than
  three different fixes, kept the codebase's testing story coherent.
- `find_element` vs `find_unique_element` is a real, deliberate split,
  not an accident: general callers who've already disambiguated via
  other criteria get first-match convenience; semantic actions with a
  bare name from the planner get strict, fail-loud uniqueness. This
  directly satisfies "fail clearly rather than silently choosing an
  arbitrary element."
- `screenshot` going from required to optional was a bigger ripple
  than it first appeared: it touched `WorldState`, `Perception`,
  `Planner`, and `GoalEvaluator`, but never `Agent` — a concrete
  demonstration that Agent's orchestration boundary was drawn in the
  right place from the start.
- The single biggest honest limitation of this phase of work: **none
  of the new Windows-specific code paths (real `pywinauto` UIA calls,
  real `win32gui` foreground-window detection, real Chrome
  interaction) have been exercised against a real Windows desktop.**
  Every test — including the end-to-end simulation — validates
  against fakes. This is a necessary consequence of the development
  environment, not a design choice, and it is the most important
  thing to do next on real hardware before trusting this in
  production use.
