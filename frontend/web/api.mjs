// The one function through which the frontend ever asks the REBORN
// engine to do something. Everything above this boundary (app.js,
// the state machine) only ever calls submitTask(command) and reacts
// to its resolution/rejection — it has no idea whether the task ran
// for real or was mocked.
//
// Currently a local mock: logs the command and resolves after a
// short simulated delay. Swapping in the real engine later means
// replacing only the body of this function — callers never change.
//
// The real connection point, once ready, is pywebview's exposed
// Python bridge:
//     return await window.pywebview.api.submit_task(command);
// (see frontend/companion_window.py's Api class, which currently
// mirrors this same mock behavior on the Python side, so both layers
// behave consistently even before they are actually wired together.)

const MOCK_DELAY_MS = 900;

export async function submitTask(command) {
  console.log("[REBORN companion] submitTask (mock):", command);

  // TODO(real engine integration): replace the two lines below with:
  //   return await window.pywebview.api.submit_task(command);
  // See JOURNEY.md's Phase 8 entry for why Agent.run() is not wired
  // in directly yet — this is a deliberate scope decision, not an
  // oversight.
  await new Promise((resolve) => setTimeout(resolve, MOCK_DELAY_MS));
  return { ok: true, command };
}
