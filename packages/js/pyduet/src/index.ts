import { afterAll, beforeAll, describe } from 'bun:test';
import type { PyfigOptions } from 'pyfig';
import { startPythonWorker, type PythonWorker } from './python.js';

type Method = (...args: never[]) => unknown;
type Methods<T> = Record<keyof T, Method>;

export type DuetLanguage = 'javascript' | 'python';

export type DuetImplementation<T extends Methods<T>> = {
  [Name in keyof T]: (...args: Parameters<T[Name]>) => Promise<Awaited<ReturnType<T[Name]>>>;
};

export interface DuetOptions<T extends Methods<T>> {
  /** JavaScript functions that define the shared contract. */
  readonly javascript: T;
  /** An importable Python module name, an absolute .py path, or a file URL. */
  readonly python: string | URL;
  /** Pyfig options, including the uv project cwd and optional interpreter request. */
  readonly runtime?: PyfigOptions;
}

/** Register the same Bun tests for each implementation. Await calls in the test bodies. */
export function duet<T extends Methods<T>>(
  name: string,
  options: DuetOptions<T>,
  tests: (implementation: DuetImplementation<T>, language: DuetLanguage) => void,
): void {
  const names = Object.keys(options.javascript) as (keyof T & string)[];
  if (names.length === 0) throw new Error('Pyduet requires at least one JavaScript function.');

  const javascript = bindMethods<T>(names, async (method, args) =>
    Reflect.apply(options.javascript[method], options.javascript, args)
  );
  describe(`${name} (javascript)`, () => tests(javascript, 'javascript'));

  describe(`${name} (python)`, () => {
    let worker: PythonWorker | undefined;
    let finished = false;
    beforeAll(async () => {
      const started = await startPythonWorker(options.python, options.runtime);
      if (finished) {
        await started.close();
        return;
      }
      worker = started;
      await worker.load(names);
    }, 60_000);
    afterAll(async () => {
      finished = true;
      await worker?.close();
    });

    const python = bindMethods<T>(names, async (method, args) => {
      if (!worker) throw new Error('Call Python implementations inside a Pyduet test or test hook.');
      return worker.call(method, args);
    });
    tests(python, 'python');
  });
}

function bindMethods<T extends Methods<T>>(
  names: readonly (keyof T & string)[],
  invoke: (method: keyof T & string, args: unknown[]) => Promise<unknown>,
): DuetImplementation<T> {
  return Object.fromEntries(names.map(method => [
    method,
    (...args: unknown[]) => invoke(method, args),
  ])) as unknown as DuetImplementation<T>;
}
