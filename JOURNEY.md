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

---

## Entry 13 — Structured semantic UI selectors

**Context — real Windows validation was performed since Entry 12,
reported separately, not reproduced or re-verified within this
entry's work:** on an actual Windows machine, `UIAutomationService`
enumerated the desktop, found a real Chrome window ("Using Striver
Sheet - Google Chrome"), and Chrome exposed 52 UIA elements. The
address bar was discovered with `control_type="Edit"`,
`automation_id="view_1012"`, `class_name="OmniboxViewViews"`. The
production `Executor` successfully executed a real
`TypeIntoElementAction` against that real address bar —
`https://www.google.com` was typed in, and a subsequent
`PressKeyAction("enter")` successfully navigated Chrome. This
confirms the UIA execution path from Entry 6/7 is real and working,
not just simulated. **This entry's own work below was not run against
that or any other live Windows session** — see the closing section for
exactly what remains unverified as a result.

**The problem this phase fixes:** the semantic actions built in
Entries 3/7 identify their target purely by a visible-name string
(`ClickElementAction(element="Search")`). This is fragile whenever an
element's visible name is itself the content being acted on, not a
stable label. Chrome's address bar is the concrete case: its
accessible name *is* the current URL — after any navigation, that
name changes. A query built from a name observed in one Perception
cycle (`ElementQuery(name="chatgpt.com/c/old-conversation-id")`) is
already stale, and possibly wrong, by the time a later action tries
to use it.

**What we tried:** added `ElementSelector` — a domain-level,
framework-independent structured selector
(`name`/`control_type`/`automation_id`/`class_name`, all optional, at
least one required) — as an optional field on both
`ClickElementAction` and `TypeIntoElementAction`.

**Why a new domain type instead of reusing
`services.ui_automation.ElementQuery` directly:** exactly the same
reasoning already established for `UIElementState` mirroring
`ElementInfo` in Entry 5 — the domain layer must never depend on the
services layer, or on pywinauto even transitively. `ElementSelector`
has an identical shape to `ElementQuery` but lives in `action.py`,
importing nothing but `dataclasses`. `Executor._resolve_element_query`
is the single boundary point that converts a domain `ElementSelector`
into a service-layer `ElementQuery` — the same role `Perception`
already plays converting `ElementInfo` into `UIElementState` in the
opposite direction. Confirmed directly: `action.py` still imports
only `dataclasses`, unchanged from Entry 3.

**Backward compatibility — additive, not breaking:** `element` on
both actions changed from required to `element: str = ""`, and a new
`selector: ElementSelector | None = None` field was added. Both
actions now require *either* a non-empty `element` or a `selector`
(validated in `__post_init__`) — the original
`ClickElementAction("Search")` / `TypeIntoElementAction("Search",
"hello")` construction, including positional-argument order, keeps
working completely unchanged. Verified directly: all 16 original
`test_action.py` tests still pass byte-for-byte unmodified, alongside
12 new tests covering selector-only construction, both-given
construction, and the "neither given" validation failure.

**Executor:** `_resolve_element_query(element_name, selector)`
prefers the structured selector when present (converts it 1:1 into an
`ElementQuery`), falling back to `ElementQuery(name=element_name)`
only when no selector was supplied. Both `_click_element` and
`_type_into_element` still resolve through `find_unique_element` —
unchanged from Entry 7 — so a structured selector matching more than
one element still raises `AmbiguousElementError`, wrapped into
`ExecutionError` exactly like the bare-name case. A selector is not
exempt from "fail clearly rather than silently choosing an arbitrary
element." No second matching system was introduced:
`UIAutomationService.ElementQuery`/`find_element`/`find_unique_element`
/`AmbiguousElementError` are reused as-is, unmodified.

**Planner:** `_ACTION_BUILDERS["CLICK_ELEMENT"]` and
`["TYPE_INTO_ELEMENT"]` now parse an optional `"selector"` object out
of the JSON payload (via a new `_build_element_selector` helper) into
an `ElementSelector`, falling back to `None` — and therefore to the
original bare-name path — when no selector object is present or it's
an empty dict. A malformed selector (unexpected keys, or one with zero
criteria set) surfaces as `TypeError`/`ValueError`, already caught by
`Planner._parse_response`'s existing exception handling and converted
to `PlanningError` — no new error-handling code was needed. The
prompt was extended to explicitly teach the model to prefer a
structured selector over a bare visible name when
`control_type`/`automation_id`/`class_name` are available from the
observed elements listing, and to explain why (the address-bar-name
instability problem, stated directly in the prompt).

**Tests added, by category (all passing — see test-run section for
exact commands/counts):**
- Domain: `ElementSelector` construction/validation/immutability;
  both actions accepting selector-only, both-given, and
  neither-given (rejected) construction; explicit positional
  backward-compatibility check.
- `UIAutomationService`: same-name-different-automation_id
  disambiguation (two blank-named `Edit` controls, resolved only by
  `automation_id` — directly modeling Chrome's real toolbar
  elements).
- Executor: selector preferred over a deliberately stale `element`
  string; selector-only (no element label) resolution; unchanged
  bare-name fallback when no selector given; `AmbiguousElementError`
  and `ElementNotFoundError` from a selector-based query both still
  wrapped into `ExecutionError`.
- Planner: parsing both semantic action shapes with a selector
  present, selector-only (no element label), an empty-dict selector
  correctly falling back to the bare name, an unknown selector field
  correctly raising `PlanningError`, and the original bare-name shape
  continuing to work unmodified.
- Simulated end-to-end (the most direct proof of the actual fix):
  `RealisticAddressBarUIAutomation` implements genuine AND-matching
  over an element whose `name` mutates exactly like Chrome's real
  address bar does. Two focused tests prove — through that real
  matching logic, not a hand-coded shortcut — that (a) a structured
  selector resolves the same element correctly both before and after
  its name changes, and (b) a query built from the *old* name
  genuinely fails (`ElementNotFoundError`) once the name has changed
  — reproducing the exact failure this phase exists to fix. A third
  test runs the full real `Agent`/`Perception`/`GoalEvaluator`/
  `Planner`/`Executor` pipeline with a scripted planner response using
  a structured selector, completing the goal in 2 cycles despite the
  address bar's name changing partway through — proving the fix holds
  end-to-end, not just at the matching-logic level.
- Windows integration: one new test,
  `test_find_element_by_structured_metadata_in_real_chrome_window`,
  added to the existing `windows_integration`-marked module. Uses
  `ElementQuery(control_type="Edit", class_name="OmniboxViewViews")`
  deliberately *without* hard-coding `automation_id="view_1012"` —
  that exact value was observed on one specific Chrome
  build/machine during the manual validation described above, and
  anchoring a test to it risks fragility across Chrome versions;
  `control_type` + `class_name` together are the more portable pair
  for this assertion. Skips cleanly if no Chrome window or no
  matching element is found, and explicitly fails (rather than
  silently passing) if the query turns out to be ambiguous on a given
  machine, distinguishing "test needs a tighter query" from
  "production code is broken."

**What was actually verified in this entry's work, and what was
not:**
- Verified: the full default `pytest` suite passes, including every
  test listed above, run in this (Linux) development environment
  against fakes/simulations only.
- Verified: `pytest -m windows_integration` correctly selects the (now
  4) Windows-only tests, which self-skip via their `sys.platform`
  guard here, since this environment is not Windows.
- **Not verified in this entry's work:** the new
  `test_find_element_by_structured_metadata_in_real_chrome_window`
  test has never actually been executed against a real Chrome window.
  It exists, is correctly gated behind `windows_integration`, and is
  ready to run the next time a live Windows desktop session is
  available — but running it is still an open item, not a completed
  one. The real Windows validation described in this entry's opening
  paragraph predates this entry's changes and did not exercise this
  specific new structured-selector code path.

**Architectural conclusion:** the `ElementSelector` -> `ElementQuery`
boundary conversion in `Executor` is the same shape of decision as
`UIElementState` -> `ElementInfo` translation in `Perception` (Entry
5) and the lazy-import pattern shared by `UIAutomationService`/
`Perception`/`Executor` (Entries 4/6/7) — this codebase now has three
instances of "the same architectural idea applied at a different
boundary," which is a reasonable sign the underlying principles (keep
the domain layer pure, make the services layer the single place
framework specifics are allowed to leak in) are actually load-bearing
rather than decorative.

---

## Entry 14 — Phase 8: the desktop companion MVP

**Why a companion instead of a dashboard:** REBORN's product idea is
"a tiny desktop creature that can operate the computer," not "an
enterprise SaaS control panel." A dashboard/sidebar/settings-panel
UI would compete with that idea rather than express it — every prior
entry in this journal has been about REBORN *acting* through UI
Automation without needing a heavy interface of its own; the
companion frontend exists only to give a human a small, low-friction
way to hand it a goal, not to become a second product surface with
its own navigation and state to maintain.

**Technology decision — pywebview + plain HTML/CSS/JS, not
Electron/Tauri/React+Vite:** this repository had zero Node.js build
tooling before this phase (no `package.json` anywhere). Electron
bundles an entire Chromium + Node runtime per app; Tauri requires a
Rust toolchain; React+Vite requires a JS build pipeline (bundler, dev
server, transpilation) — all real, ongoing costs unjustified by a
widget this small, whose actual logic (a state machine with six
states, one async task boundary, and thin DOM-event wiring) does not
need a component framework to stay manageable. pywebview needs only
one Python dependency, renders the existing plain HTML/CSS/JS
directly in a native OS webview control, and provides `js_api` — a
built-in Python<->JavaScript bridge — which is exactly the
"clean interface for connecting to the Python REBORN engine later"
this phase asked for, with no additional design needed to invent one.

**What was implemented:**
- `frontend/web/companion-state.mjs` — a pure, dependency-free state
  machine (`IDLE -> OPEN -> THINKING -> WORKING -> {SUCCESS, ERROR}
  -> IDLE`), unit-tested with Node's built-in test runner (no jsdom,
  no browser, no test-framework dependency) — this existed already at
  the start of this phase's work, not written new here, but is the
  foundation everything else in this entry builds on.
- `frontend/web/api.mjs` — the single function (`submitTask`) through
  which the frontend ever asks the engine to do something. Currently
  a local mock: logs the command and resolves after a short simulated
  delay. Also pre-existing at the start of this phase.
- `frontend/web/index.html` / `style.css` — the actual companion UI:
  a small circular button with an inline SVG puppy face (geometric
  shapes — no external image asset, no elaborate character
  animation), and a rounded command bubble that appears above it.
  Visual states (idle/thinking/working/success/error) are expressed
  through small CSS keyframe animations keyed off a `data-state`
  attribute — a gentle bob when idle, a head-tilt while thinking, a
  soft pulse while working, one bounce on success, one shake on
  error — deliberately lightweight, matching the explicit instruction
  not to spend this phase producing elaborate art.
- `frontend/web/app.js` — thin DOM-event wiring: translates clicks/
  keystrokes into state-machine events, reflects the resulting state
  back onto the DOM, and calls `submitTask` when a command is
  submitted. Contains no business logic of its own — everything it
  does was already covered by testing the two modules it glues
  together.
- `frontend/companion_window.py` — the pywebview desktop shell: a
  small (280x260), frameless, transparent, always-on-top,
  draggable-by-background window loading `index.html`, with an `Api`
  class exposed as `window.pywebview.api.*`. `Api.submit_task`
  currently mirrors `api.mjs`'s mock exactly on the Python side, so
  both layers behave consistently even before they're actually wired
  together.

**Backward/forward compatibility — the actual engine connection
point:** `Api.submit_task(command: str) -> dict` is deliberately
shaped to match what a real integration will need (a command string
in, a dict with at least `"ok"` out). Swapping the mock for a real
call means replacing only two things: `api.mjs`'s body (uncomment
`window.pywebview.api.submit_task(command)`, delete the
`setTimeout`), and `Api.submit_task`'s body (call into
`reborn.services.agent.Agent.run()` or an equivalent, instead of
printing and returning a fixed payload). Neither the frontend's call
site nor the `Api` class's shape needs to change. This phase
deliberately does not make that swap — Phase 8's brief was the
companion frontend, and the existing repository does not yet expose
an "extremely clean interface" for one-shot task submission from
outside the `Agent.run(Goal, ...)` loop shape (it takes a `Goal`
object and drives a full observe/evaluate/plan/execute cycle to
completion or failure, not a fire-and-forget task queue) — building
that interface well is future work, not something to improvise
quickly inside a frontend-focused phase.

**Architectural boundary respected:** `companion_window.py` imports
nothing from `reborn.domain` or `reborn.services`. No pywinauto,
pyautogui, Planner, Agent, or GoalEvaluator logic exists anywhere in
`frontend/`. The frontend is not the agent — it is a small client
that will eventually call the agent through one narrow function.

**What was actually tested, and how — honestly, not glossed over:**
- `node --test frontend/web/*.test.mjs`: **20 passed** — 17
  pre-existing state-machine tests (unmodified) + 3 new tests added
  in this entry's work covering `submitTask`'s mock resolution,
  logging, and async-not-sync behavior. (Note: a bare directory path
  like `node --test frontend/web/` does not reliably auto-discover
  `.test.mjs` files on the Node version in this environment
  — v22.22.2 — confirmed by direct reproduction; the glob form above
  is what actually works, and the stale comment in
  `companion-state.test.mjs` referencing the non-working form was
  corrected as part of this entry's verification.)
- `pytest` (Python suite): **202 passed, 1 skipped, 4 deselected** —
  identical counts to before this phase's changes; nothing in the
  existing engine was touched or broken.
- `frontend/companion_window.py` was verified to **import cleanly**
  and its `Api.submit_task` method was called directly and verified
  to return the correct mock payload — entirely headless, no GUI
  involved.
- **What was explicitly NOT tested, stated plainly:** this
  environment has no display and no GTK/Qt backend available
  (confirmed directly: `DISPLAY` is unset, `import gi;
  gi.require_version("Gtk", "3.0")` raises `ValueError: Namespace Gtk
  not available`). `webview.start()` was never called. No one has
  ever seen this window actually render — not the transparency, not
  the frameless/draggable behavior, not the always-on-top behavior,
  not the puppy SVG's appearance, not the bubble's animations, not
  the real pywebview JS<->Python bridge actually connecting end to
  end. Every claim above about the UI's *behavior* is a claim about
  the code that was written, not an observation of it running. This
  mirrors the exact honesty pattern established in Entry 10/13 for
  real Windows UI Automation testing, applied here to real window
  rendering.
- `app.js` itself (the DOM wiring) has zero automated test coverage.
  Testing it properly would require jsdom or a real
  browser/webview-driving tool (Playwright, or pywebview's own
  headless test mode) — meaningfully heavier tooling than anything
  else in this project's frontend, and a deliberate line not crossed
  in this phase per the explicit instruction not to build "an
  enormous test suite for a tiny UI." This is a real gap, not an
  oversight: the ten functional requirements this phase listed
  (companion appears, is clickable, bubble opens, input focuses,
  Enter submits, etc.) are implemented in `app.js` but verified only
  by code review here, not by an automated test or a human clicking
  through the actual running app.

**What remains before this is a real, verified companion:**
1. Actually run `python frontend/companion_window.py` on a real
   desktop (Windows, matching the project's target platform) and
   visually confirm the window renders, is transparent, floats
   above other windows, is draggable, and that clicking it truly
   opens the bubble with working keyboard focus.
2. Decide on and build the real `Api.submit_task` <-> `Agent`
   integration — including deciding what "one command in, one result
   out" should mean for an agent whose real interface is
   goal-driven multi-cycle execution, not a single request/response.
3. Consider `app.js` test coverage if the interaction logic grows
   past what code review can reliably verify.
