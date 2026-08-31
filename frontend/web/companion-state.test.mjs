// Run with: node --test frontend/web/*.test.mjs
// (a bare directory path, e.g. `node --test frontend/web/`, does not
// reliably auto-discover .test.mjs files on every Node version —
// verified directly on Node v22.22.2 in this environment; the glob
// form above is what actually works.)
//
// Uses only Node's built-in test runner and assert module — no
// jsdom, no test framework dependency, matching the project's
// "smallest sensible implementation" principle for a tiny UI. This
// is intentionally separate from the Python `pytest` suite; it does
// not run as part of `pytest` and does not affect it.

import { test } from "node:test";
import assert from "node:assert/strict";
import { nextState, STATES, EVENTS } from "./companion-state.mjs";

test("idle -> open on OPEN", () => {
  assert.equal(nextState(STATES.IDLE, EVENTS.OPEN), STATES.OPEN);
});

test("open -> idle on CLOSE", () => {
  assert.equal(nextState(STATES.OPEN, EVENTS.CLOSE), STATES.IDLE);
});

test("open -> thinking on SUBMIT", () => {
  assert.equal(nextState(STATES.OPEN, EVENTS.SUBMIT), STATES.THINKING);
});

test("thinking -> working on ADVANCE", () => {
  assert.equal(nextState(STATES.THINKING, EVENTS.ADVANCE), STATES.WORKING);
});

test("working -> success on SUCCEED", () => {
  assert.equal(nextState(STATES.WORKING, EVENTS.SUCCEED), STATES.SUCCESS);
});

test("working -> error on FAIL", () => {
  assert.equal(nextState(STATES.WORKING, EVENTS.FAIL), STATES.ERROR);
});

test("success -> idle on RESET", () => {
  assert.equal(nextState(STATES.SUCCESS, EVENTS.RESET), STATES.IDLE);
});

test("error -> idle on RESET", () => {
  assert.equal(nextState(STATES.ERROR, EVENTS.RESET), STATES.IDLE);
});

test("SUBMIT while thinking is a no-op (cannot resubmit mid-task)", () => {
  assert.equal(nextState(STATES.THINKING, EVENTS.SUBMIT), STATES.THINKING);
});

test("SUBMIT while working is a no-op", () => {
  assert.equal(nextState(STATES.WORKING, EVENTS.SUBMIT), STATES.WORKING);
});

test("OPEN while already open is a no-op", () => {
  assert.equal(nextState(STATES.OPEN, EVENTS.OPEN), STATES.OPEN);
});

test("CLOSE while idle is a no-op", () => {
  assert.equal(nextState(STATES.IDLE, EVENTS.CLOSE), STATES.IDLE);
});

test("SUCCEED while idle is a no-op (stale/late callback guard)", () => {
  assert.equal(nextState(STATES.IDLE, EVENTS.SUCCEED), STATES.IDLE);
});

test("FAIL while idle is a no-op", () => {
  assert.equal(nextState(STATES.IDLE, EVENTS.FAIL), STATES.IDLE);
});

test("RESET while open is a no-op (only success/error can reset)", () => {
  assert.equal(nextState(STATES.OPEN, EVENTS.RESET), STATES.OPEN);
});

test("unknown current state defaults to itself unchanged", () => {
  assert.equal(nextState("nonexistent-state", EVENTS.OPEN), "nonexistent-state");
});

test("full happy path: idle -> open -> thinking -> working -> success -> idle", () => {
  let state = STATES.IDLE;
  state = nextState(state, EVENTS.OPEN);
  assert.equal(state, STATES.OPEN);
  state = nextState(state, EVENTS.SUBMIT);
  assert.equal(state, STATES.THINKING);
  state = nextState(state, EVENTS.ADVANCE);
  assert.equal(state, STATES.WORKING);
  state = nextState(state, EVENTS.SUCCEED);
  assert.equal(state, STATES.SUCCESS);
  state = nextState(state, EVENTS.RESET);
  assert.equal(state, STATES.IDLE);
});
