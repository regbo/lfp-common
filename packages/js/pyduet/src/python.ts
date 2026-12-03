import { execFile, type ChildProcess } from 'node:child_process';
import { isAbsolute } from 'node:path';
import { createInterface } from 'node:readline';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';
import { pyfig, type PyfigOptions } from 'pyfig';

const RUNNER = fileURLToPath(new URL('./runner.py', import.meta.url));
const PYTHON_PROCESS = 'The Pyduet Python subprocess';
const runCommand = promisify(execFile);

type Request = { methods: readonly string[] } | { method: string; args: unknown[] };
type Reply = { id: number } & ({ result: unknown } | { error: string });

interface PendingCall {
  resolve(value: unknown): void;
  reject(error: Error): void;
}

export interface PythonWorker {
  load(methods: readonly string[]): Promise<void>;
  call(method: string, args: unknown[]): Promise<unknown>;
  close(): Promise<void>;
}

export async function startPythonWorker(
  target: string | URL,
  options?: PyfigOptions,
): Promise<PythonWorker> {
  const module = typeof target !== 'string' || target.startsWith('file:')
    ? fileURLToPath(target)
    : target;
  const file = isAbsolute(module);
  if (!file && module.endsWith('.py')) {
    throw new Error(`Use an absolute path or file URL for Python file ${module}.`);
  }
  const runtime = await pyfig(options);
  const child = await runtime.python.spawn('-X', 'utf8', '-u', RUNNER, file ? 'file' : 'module', module, {
    detached: process.platform !== 'win32',
    stdio: ['pipe', 'pipe', 'inherit'],
  });
  const { stdin, stdout } = child;
  if (!stdin || !stdout) {
    child.kill();
    throw new Error(`${PYTHON_PROCESS} did not open its pipes.`);
  }

  const pending = new Map<number, PendingCall>();
  let nextId = 0;
  let failure: Error | undefined;
  let closing = false;

  function fail(error: Error): void {
    failure ??= error;
    for (const call of pending.values()) call.reject(failure);
    pending.clear();
  }

  child.on('error', fail);
  stdin.on('error', fail);
  stdout.on('error', fail);
  const exited = new Promise<boolean>(resolve => {
    child.once('close', (code, signal) => {
      fail(new Error(`${PYTHON_PROCESS} exited (${signal ?? `code ${code}`}).`));
      resolve(true);
    });
  });

  const lines = createInterface({ input: stdout, crlfDelay: Infinity });
  lines.on('line', (line: string) => {
    try {
      const reply = JSON.parse(line) as Reply;
      const call = pending.get(reply.id);
      if (!call || !('result' in reply || typeof reply.error === 'string')) {
        throw new Error('Unexpected reply.');
      }
      pending.delete(reply.id);
      if ('error' in reply) call.reject(new Error(reply.error));
      else call.resolve(reply.result);
    } catch (cause) {
      fail(new Error(`${PYTHON_PROCESS} sent an invalid reply.`, { cause }));
    }
  });

  const request = async (fields: Request): Promise<unknown> => {
    if (failure) throw failure;
    if (closing) throw new Error(`${PYTHON_PROCESS} is closing.`);
    const id = nextId++;
    const line = JSON.stringify({ id, ...fields });
    return new Promise((resolve, reject) => {
      pending.set(id, { resolve, reject });
      stdin.write(`${line}\n`, error => {
        if (error) fail(error);
      });
    });
  };

  return {
    async load(methods) {
      await request({ methods });
    },
    call(method, args) {
      return request({ method, args });
    },
    async close() {
      closing = true;
      stdin.end();
      if (await Promise.race([exited, delay(1_000, false, { ref: false })])) return;

      await killPythonProcessTree(child);
      await Promise.race([exited, delay(1_000, false, { ref: false })]);
      throw new Error(`${PYTHON_PROCESS} failed to exit after its input closed.`);
    },
  };
}

async function killPythonProcessTree(child: ChildProcess): Promise<void> {
  if (child.pid === undefined || child.exitCode !== null || child.signalCode !== null) return;

  // uv can be the immediate child, with the contract running in its own process.
  try {
    if (process.platform === 'win32') {
      await runCommand('taskkill.exe', ['/PID', String(child.pid), '/T', '/F'], {
        windowsHide: true,
        timeout: 2_000,
      });
    } else {
      process.kill(-child.pid, 'SIGKILL');
    }
  } catch {
    child.kill('SIGKILL');
  }
}
