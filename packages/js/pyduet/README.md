# pyduet

Run the same Bun tests against JavaScript and Python implementations of a contract. Keep the
assertions in one `.test.ts` file and write the Python implementation or adapter as ordinary Python.

## Example

```typescript
// identity.test.ts
import { expect, test } from 'bun:test';
import { fileURLToPath } from 'node:url';
import { duet } from 'pyduet';

duet('identity', {
  javascript: {
    normalizeName: (name: string) => name.trim().toLowerCase(),
  },
  python: new URL('./identity.py', import.meta.url),
  runtime: {
    cwd: fileURLToPath(new URL('.', import.meta.url)),
    python: 'cpython@3.12',
  },
}, ({ normalizeName }) => {
  test('normalizes names', async () => {
    expect(await normalizeName('  Example  ')).toBe('example');
  });
});
```

```python
# identity.py
def normalize_name(name: str) -> str:
    return name.strip().lower()
```

Run `bun test`. Bun lists each test under JavaScript and Python suites. The definition callback also
receives the language label if an assertion needs it. Install it with `bun add -d pyduet`.

## Python contracts

- Point `python` at an importable module name, an absolute `.py` path, or a file URL. Point
  `runtime.cwd` at the uv project when it differs from the Bun working directory.
- Set `runtime.python` to a uv request such as `cpython@3.12` or `cpython>=3.11,<3.14`.
  Omitting it uses Pyfig and uv's normal interpreter discovery. Each suite gets its own Python
  process. uv can synchronize the project before starting it. Set `runtime.env.UV_LOCKED` to `'1'`
  to require an up-to-date lockfile.
- Define one Python callable for each JavaScript function. The bridge maps `snake_case` function
  names to `camelCase` and honors `__all__` when present. Both sync and async Python functions work.
  Await each call in your tests.
- Use JSON-shaped arguments. Object keys pass through unchanged, and arguments are positional.
  A thin Python adapter can turn an options object into keyword arguments.
  Dataclasses, enums, dates, and Pydantic models can also be returned as plain values. Python
  failures reject with a traceback.

The shared-suite pattern comes from the [dbx-model-catalog test harness](https://github.com/reggie-db/dbx-model-catalog/tree/main/packages/test/harness).
