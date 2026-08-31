// Pure state machine for the companion's visual states.
//
// Deliberately has zero DOM, timer, or network dependencies, so it
// can be unit-tested directly (see companion-state.test.mjs) with
// nothing beyond Node's built-in test runner — no browser, no jsdom,
// no npm test-framework dependency. app.js is the only place this
// module's output is used to actually touch the DOM.

export const STATES = Object.freeze({
  IDLE: "idle",
  OPEN: "open",
  THINKING: "thinking",
  WORKING: "working",
  SUCCESS: "success",
  ERROR: "error",
});

export const EVENTS = Object.freeze({
  OPEN: "open", // user clicks the companion
  CLOSE: "close", // Escape, or click outside the bubble
  SUBMIT: "submit", // Enter with a non-empty command
  ADVANCE: "advance", // deterministic thinking -> working step, no user choice involved
  SUCCEED: "succeed", // the task boundary resolved
  FAIL: "fail", // the task boundary rejected
  RESET: "reset", // return to idle from success/error
});

const TRANSITIONS = {
  [STATES.IDLE]: { [EVENTS.OPEN]: STATES.OPEN },
  [STATES.OPEN]: { [EVENTS.CLOSE]: STATES.IDLE, [EVENTS.SUBMIT]: STATES.THINKING },
  [STATES.THINKING]: { [EVENTS.ADVANCE]: STATES.WORKING },
  [STATES.WORKING]: { [EVENTS.SUCCEED]: STATES.SUCCESS, [EVENTS.FAIL]: STATES.ERROR },
  [STATES.SUCCESS]: { [EVENTS.RESET]: STATES.IDLE },
  [STATES.ERROR]: { [EVENTS.RESET]: STATES.IDLE },
};

/**
 * Given the current state and an event, returns the next state.
 *
 * An event with no defined transition for the current state is a
 * no-op — returns the current state unchanged — rather than an
 * error. This matters concretely: pressing Enter again while already
 * "thinking", or a stale/late succeed callback arriving after the
 * user has already reset to idle, must be silently ignored rather
 * than corrupt the UI or throw.
 */
export function nextState(current, event) {
  const transitionsForState = TRANSITIONS[current];
  if (!transitionsForState) return current;
  return transitionsForState[event] ?? current;
}
