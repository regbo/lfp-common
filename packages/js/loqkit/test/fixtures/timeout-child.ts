import { rejects } from "node:assert/strict";
import * as workerThreads from "node:worker_threads";
import { LockTimeoutError, withLock } from "../../src/index.js";

// Top-level await alone cannot keep Node alive while the inner call waits.
const options = { namespace: "timeout-test", key: "same", scope: { flock: false } };
await withLock({}, async () => {
  try {
    await withLock({}, () => {}, { ...options, timeout: 200 });
    throw new Error("The inner lock should time out");
  } catch (error) {
    if (!(error instanceof LockTimeoutError)) throw error;
    console.log(error.code);
  }
}, options);

if (typeof workerThreads.locks?.request === "function") {
  // Isolate the worker layer so the in-memory lock cannot mask contention.
  const immediate = {
    key: "worker-probe",
    namespace: "loqkit-test",
    scope: { memory: false, worker: true, flock: false, poll: false },
    timeout: 0,
  };
  await withLock({}, async () => {
    await rejects(withLock({}, () => {}, immediate), LockTimeoutError);
  }, immediate);
}
