// Run with: node --test frontend/web/*.test.mjs
//
// Exercises the mock submitTask boundary in isolation — no DOM, no
// pywebview, no real engine. This is what "command reaches the task
// boundary" means at the unit level for this phase: the boundary
// itself resolves correctly and is exercised, independent of the UI
// wiring that calls it (see app.js, which has no automated test
// coverage of its own — see JOURNEY.md's Phase 8 entry for why).

import { test } from "node:test";
import assert from "node:assert/strict";
import { submitTask } from "./api.mjs";

test("submitTask resolves with ok:true and echoes the command", async () => {
  const result = await submitTask("Open Google");
  assert.deepEqual(result, { ok: true, command: "Open Google" });
});

test("submitTask logs the command it received", async () => {
  const originalLog = console.log;
  const logged = [];
  console.log = (...args) => logged.push(args.join(" "));
  try {
    await submitTask("Open Notepad");
  } finally {
    console.log = originalLog;
  }
  assert.ok(logged.some((line) => line.includes("Open Notepad")));
});

test("submitTask does not resolve synchronously (a real engine call will also be async)", async () => {
  let resolved = false;
  const promise = submitTask("anything").then(() => {
    resolved = true;
  });
  assert.equal(resolved, false);
  await promise;
  assert.equal(resolved, true);
});
