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
