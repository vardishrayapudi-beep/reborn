# REBORN Architecture

REBORN is an autonomous desktop agent for Windows. This document describes
how it is built today and the perception design it is moving toward.

## Current implementation

Each cycle runs one loop:

```
Perception -> GoalEvaluator -> Planner -> Executor -> (observe again)
```

- **Perception** captures the full virtual screen (all monitors) as a
  screenshot and reads the active window's title and process name.
- **WorldState** is the unified, read-only snapshot of those observable facts:
  a timestamp, the screenshot, and the active window. A fresh one is produced
  every cycle.
- **GoalEvaluator** and **Planner** send the screenshot to a vision-capable
  model. The Planner returns exactly one action: click at coordinates, type
  text, press a key, open an app, or wait.
- **Executor** performs that action. Interaction is coordinate-based.
- **Target acquisition** runs once before the loop. If the goal needs a
  specific app, the TargetResolver names it and the StrategyEngine gets it open
  by the best route (reuse, launch, web version, or an approved install),
  verifying each attempt from a fresh observation. The active window is
  checked by title and process name; that check is also a heuristic.

Today REBORN depends entirely on screenshots. It does not read Windows UI
Automation data.

---

# REBORN - Hybrid Screen Perception System

> **Status: proposed architecture.** This describes the intended design. It
> is *not* a claim that both perception methods are already implemented.

REBORN will use a hybrid perception approach to understand the desktop
environment.

## 1. Primary: Windows UI Automation

- Retrieve accessible UI elements from Windows.
- Identify buttons, text fields, menus, headings and other controls.
- Extract properties such as element name, control type, Automation ID and
  enabled state.
- Prefer semantic interaction instead of relying on screen coordinates.

## 2. Fallback: Screenshot-Based Visual Perception

When UI Automation cannot identify or access an element:

- Capture the current desktop screenshot.
- Send the screenshot to a Vision AI model.
- Identify relevant visual elements and their approximate screen positions.
- Convert the visual understanding into structured information for planning.
- Use coordinate-based interaction when semantic interaction is unavailable.

## 3. Unified Perception Pipeline

```
Desktop Environment
   |-- UI Automation (primary)
   |      -> Structured UI elements
   '-- Screenshot Vision (fallback)
          -> Visual elements and coordinates
                    |
                    v
   Unified WorldState
   (observable desktop facts with their sources)
                    |
                    v
   GoalEvaluator -> Planner -> Executor
                    |
                    v
   Observe again and verify the result
```

## Core design principle

**UI Automation first, visual perception when necessary.**

REBORN should not depend entirely on screenshots or entirely on Windows UI
Automation. It should use whichever observation method provides reliable
information for the current application.
