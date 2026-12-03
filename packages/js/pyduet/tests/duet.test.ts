import { expect, test } from 'bun:test';
import { fileURLToPath } from 'node:url';
import { duet } from '../src/index.js';
import { startPythonWorker } from '../src/python.js';

const runtime = {
  cwd: fileURLToPath(new URL('../../../../', import.meta.url)),
  python: 'cpython>=3.11',
  env: { UV_LOCKED: '1' },
};
const contract = new URL('./fixtures/contract.py', import.meta.url);

duet('labels', {
  javascript: {
    makeLabel: (value: { display_name: string }) => ({ label: value.display_name.toUpperCase() }),
    repeat: async (value: string, count: number) => Array<string>(count).fill(value),
    implementation: () => 'CPython',
    broken: () => { throw new Error('broken contract'); },
  },
  python: contract,
  runtime,
}, (api, language) => {
  test('round-trips Unicode JSON and dataclasses', async () => {
    expect(await api.makeLabel({ display_name: 'café' })).toEqual({ label: 'CAFÉ' });
  });

  test('pairs concurrent calls with their replies', async () => {
    expect(await Promise.all([api.repeat('x', 2), api.repeat('y', 1)])).toEqual([['x', 'x'], ['y']]);
  });

  test('uses the requested interpreter', async () => {
    expect(await api.implementation()).toBe('CPython');
  });

  test('reports errors and remains usable', async () => {
    if (language === 'python') {
      await expect(api.broken()).rejects.toThrow('ValueError: broken contract');
    } else {
      await expect(api.broken()).rejects.toThrow('broken contract');
    }
    expect(await api.repeat('ok', 1)).toEqual(['ok']);
  });
});

duet('operator', {
  javascript: { add: (a: number, b: number) => a + b },
  python: 'operator',
}, api => {
  test('loads a dotted Python module with Pyfig defaults', async () => {
    expect(await api.add(2, 3)).toBe(5);
  });
});

test('reports missing Python functions at suite setup', async () => {
  const worker = await startPythonWorker(fileURLToPath(contract), runtime);
  try {
    await expect(worker.load(['missingMethod'])).rejects.toThrow('missing functions: missingMethod');
  } finally {
    await worker.close();
  }
});

test('terminates the Python process when a call blocks shutdown', async () => {
  const worker = await startPythonWorker(contract, runtime);
  try {
    await worker.load(['processId', 'stall']);
    const pid = await worker.call('processId', []) as number;
    const [stalled, closed] = await Promise.allSettled([worker.call('stall', []), worker.close()]);
    expect(stalled.status).toBe('rejected');
    expect(closed).toEqual({
      status: 'rejected',
      reason: new Error('The Pyduet Python subprocess failed to exit after its input closed.'),
    });
    expect(() => process.kill(pid, 0)).toThrow();
  } finally {
    await worker.close();
  }
});
