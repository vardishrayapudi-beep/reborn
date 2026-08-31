// DOM wiring for the companion. Deliberately thin: all real logic
// lives in companion-state.mjs (the state machine, unit-tested) and
// api.mjs (the task boundary, unit-tested). This file's only job is
// translating DOM events into state-machine events and reflecting
// the resulting state back onto the DOM — see JOURNEY.md's Phase 8
// entry for why this file itself has no automated test coverage.

import { nextState, STATES, EVENTS } from "./companion-state.mjs";
import { submitTask } from "./api.mjs";

const root = document.getElementById("companion-root");
const companionButton = document.getElementById("companion");
const bubble = document.getElementById("bubble");
const commandEcho = document.getElementById("command-echo");
const status = document.getElementById("status");
const input = document.getElementById("command-input");

const ADVANCE_DELAY_MS = 450; // thinking -> working: a deterministic pacing beat, not a real wait
const AUTO_RESET_DELAY_MS = 1500; // how long success/error stays visible before returning to idle

let state = STATES.IDLE;
let lastCommand = "";

function dispatch(event) {
  const next = nextState(state, event);
  if (next === state) return; // no-op transitions are intentional, not errors — see companion-state.mjs
  state = next;
  render();
  runSideEffects(state);
}

function render() {
  root.dataset.state = state;
  bubble.hidden = state === STATES.IDLE;

  const submitted = state === STATES.THINKING || state === STATES.WORKING || state === STATES.SUCCESS || state === STATES.ERROR;
  input.hidden = submitted;
  commandEcho.hidden = !submitted;

  if (state === STATES.OPEN) {
    status.textContent = "";
    input.value = "";
    // Bubble must actually be visible (hidden was just cleared) before
    // focusing, or some browsers/webview backends silently drop focus.
    requestAnimationFrame(() => input.focus());
  } else if (submitted) {
    commandEcho.textContent = `"${lastCommand}"`;
  }
}

function runSideEffects(current) {
  if (current === STATES.THINKING) {
    status.textContent = "Thinking…";
    window.setTimeout(() => dispatch(EVENTS.ADVANCE), ADVANCE_DELAY_MS);
  } else if (current === STATES.WORKING) {
    status.textContent = "Working…";
    runTask(lastCommand);
  } else if (current === STATES.SUCCESS) {
    status.textContent = "Done ✓";
    window.setTimeout(() => dispatch(EVENTS.RESET), AUTO_RESET_DELAY_MS);
  } else if (current === STATES.ERROR) {
    status.textContent = "Something went wrong";
    window.setTimeout(() => dispatch(EVENTS.RESET), AUTO_RESET_DELAY_MS);
  }
}

async function runTask(command) {
  try {
    const result = await submitTask(command);
    dispatch(result && result.ok ? EVENTS.SUCCEED : EVENTS.FAIL);
  } catch (err) {
    console.error("[REBORN companion] task failed:", err);
    dispatch(EVENTS.FAIL);
  }
}

companionButton.addEventListener("click", () => {
  if (state === STATES.IDLE) {
    dispatch(EVENTS.OPEN);
  } else if (state === STATES.SUCCESS || state === STATES.ERROR) {
    // Let the user dismiss a finished result immediately rather than
    // waiting out AUTO_RESET_DELAY_MS.
    dispatch(EVENTS.RESET);
  }
});

input.addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    const command = input.value.trim();
    if (!command) return; // nothing to submit; leave the bubble open
    lastCommand = command;
    dispatch(EVENTS.SUBMIT);
  } else if (event.key === "Escape") {
    dispatch(EVENTS.CLOSE);
  }
});

document.addEventListener("click", (event) => {
  if (state !== STATES.OPEN) return;
  if (root.contains(event.target)) return;
  dispatch(EVENTS.CLOSE);
});

render();
