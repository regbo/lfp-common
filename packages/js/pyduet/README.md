# pyduet

Run the same Bun assertions against JavaScript and Python implementations.

## Quick start

```sh
bun add -d pyduet
```

Put these files next to each other and run `bun test` from your project directory. Pyduet uses
Pyfig behind the scenes to find uv and select the Python interpreter for that project.

```typescript
// identity.test.ts
import { expect, test } from 'bun:test';
import { duet } from 'pyduet';

duet('identity', {
  javascript: {
    normalizeName: (name: string, uppercase = false) => {
      const trimmed = name.trim();
      return uppercase ? trimmed.toUpperCase() : trimmed.toLowerCase();
    },
  },
  python: new URL('./identity.py', import.meta.url),
}, ({ normalizeName }) => {
  test('normalizes names', async () => {
    expect(await normalizeName('  Example  ')).toBe('example');
    expect(await normalizeName('  Example  ', true)).toBe('EXAMPLE');
  });
});
```

```python
# identity.py
def normalize_name(name: str, uppercase: bool = False) -> str:
    trimmed = name.strip()
    return trimmed.upper() if uppercase else trimmed.lower()
```

Bun reports the assertions under `identity (javascript)` and `identity (python)`. Pyduet infers
`normalizeName(name: string, uppercase?: boolean): Promise<string>` from the JavaScript function
and gives both suites that signature. Await calls in either suite. The assertions check that the
Python implementation meets the same contract.

## Arrays, options, and structured results

Pass an array of records and an optional settings object. Python receives a list of dictionaries
and returns a dataclass that appears as a plain object in Bun.

```typescript
// inventory.test.ts
import { expect, test } from 'bun:test';
import { duet } from 'pyduet';

type Item = { name: string; active: boolean };
type SummaryOptions = { includeInactive?: boolean };

function summarize(items: Item[], { includeInactive = false }: SummaryOptions = {}) {
  const names = items.filter(item => item.active || includeInactive).map(item => item.name);
  return { names, count: names.length, first: names.at(0) ?? null };
}

duet('inventory', {
  javascript: { summarize },
  python: new URL('./inventory.py', import.meta.url),
}, ({ summarize }) => {
  test('filters inactive items by default', async () => {
    const items = [{ name: 'Pen', active: true }, { name: 'Pad', active: false }];
    expect(await summarize(items)).toEqual({ names: ['Pen'], count: 1, first: 'Pen' });
    expect(await summarize(items, { includeInactive: true })).toEqual({
      names: ['Pen', 'Pad'],
      count: 2,
      first: 'Pen',
    });
  });

  test('returns null for an empty inventory', async () => {
    expect(await summarize([])).toEqual({ names: [], count: 0, first: null });
  });
});
```

```python
# inventory.py
from dataclasses import dataclass
from typing import TypedDict


class Item(TypedDict):
    name: str
    active: bool


class SummaryOptions(TypedDict, total=False):
    includeInactive: bool


@dataclass
class Summary:
    names: list[str]
    count: int
    first: str | None


def summarize(items: list[Item], options: SummaryOptions | None = None) -> Summary:
    include_inactive = (options or {}).get("includeInactive", False)
    names = [item["name"] for item in items if item["active"] or include_inactive]
    return Summary(names, len(names), names[0] if names else None)
```

Pyduet maps Python `snake_case` function names to JavaScript `camelCase`. Object keys keep
their spelling, including `includeInactive` in this example. Arguments are positional. Omit an
optional argument to use its Python default, and use `null` when you mean Python `None`.
A Python adapter can unpack an options dictionary into keyword arguments. Sync and async
functions both work. Enums, dates, and Pydantic models can also return plain JSON values.
Python exceptions reject with their traceback.

## Use an existing Python module

Pass a dotted module name, such as `operator` or `my_project.testing.contracts`. File-based
contracts also accept an absolute `.py` path or a file URL.

```typescript
// operator.test.ts
import { expect, test } from 'bun:test';
import { duet } from 'pyduet';

duet('operators', {
  javascript: {
    add: (left: number, right: number) => left + right,
    contains: (items: string[], item: string) => items.includes(item),
  },
  python: 'operator',
}, ({ add, contains }) => {
  test('adds numbers and checks membership', async () => {
    expect(await add(2, 3)).toBe(5);
    expect(await contains(['pen', 'pad'], 'pen')).toBe(true);
  });
});
```

## Advanced runtime configuration

Pass `runtime` to `duet` when a suite needs a different working directory, interpreter, or
environment. It accepts Pyfig options. For example, the following options target a sibling
uv project and require it to have a current lockfile.

```typescript
import { fileURLToPath } from 'node:url';

const runtime = {
  cwd: fileURLToPath(new URL('../python/', import.meta.url)),
  python: 'cpython@3.12',
  env: { UV_LOCKED: '1' },
};
```

Each Python suite runs in its own subprocess. With the default settings, uv discovers the project
from the Bun working directory and can synchronize its environment before loading the module.
The test-definition callback also receives a second argument, `'javascript'` or `'python'`,
for assertions that need to identify the runtime.
