import type { ZodType } from 'zod';

type ZodNamespace = typeof import('zod').z;
export type StructuredValueKind = 'array' | 'object';

export function toEnvironmentKey(value: string): string {
  return value
    .replace(/([a-z0-9])([A-Z])/gu, '$1_$2')
    .replace(/^@/u, '')
    .replace(/[^a-zA-Z0-9]+/gu, '_')
    .replace(/^_+|_+$/gu, '')
    .toUpperCase();
}

export function resolveEnvironmentPrefix(
  configured: string | false | undefined,
  projectName: string,
): string | false {
  if (configured === false) return false;
  const translated = toEnvironmentKey(configured ?? projectName);
  if (!translated) throw new TypeError('The environment prefix must contain a letter or number.');
  return `${translated}_`;
}

/**
 * Fireargs handles structured argv values, but an environment variable reaches
 * Commander as one string. Detect only unambiguous JSON containers so scalar
 * coercion and Fireargs' native parsing remain untouched.
 */
export function structuredValueKind(
  schema: ZodType | undefined,
  zod: ZodNamespace,
  seen = new Set<ZodType>(),
): StructuredValueKind | undefined {
  if (!schema || seen.has(schema)) return undefined;
  seen.add(schema);

  if (schema instanceof zod.ZodArray || schema instanceof zod.ZodTuple) return 'array';
  if (schema instanceof zod.ZodObject || schema instanceof zod.ZodRecord) return 'object';
  if (schema instanceof zod.ZodUnion) {
    const kinds = schema.options.map(option => (
      structuredValueKind(option as ZodType, zod, new Set(seen))
    )).filter((kind): kind is StructuredValueKind => kind !== undefined);
    const unique = new Set(kinds);
    return unique.size === 1 ? kinds[0] : undefined;
  }
  if (schema instanceof zod.ZodPipe) {
    return structuredValueKind(schema.in as ZodType, zod, seen);
  }

  const wrapper = schema as ZodType & { unwrap?: () => ZodType };
  return typeof wrapper.unwrap === 'function'
    ? structuredValueKind(wrapper.unwrap(), zod, seen)
    : undefined;
}

export function decodeStructuredValue(value: string, kind: StructuredValueKind): unknown {
  try {
    return JSON.parse(value) as unknown;
  } catch {
    // A non-JSON string may still be useful to an array schema or a union.
  }
  return kind === 'array' ? splitArrayValue(value) ?? value : value;
}

/** Split comma- or whitespace-delimited shell words without interpreting operators. */
function splitArrayValue(value: string): string[] | undefined {
  const result: string[] = [];
  let token = '';
  let quote: '"' | "'" | undefined;
  let escaped = false;
  let started = false;

  for (const character of value) {
    if (escaped) {
      token += character;
      escaped = false;
      started = true;
    } else if (character === '\\') {
      escaped = true;
      started = true;
    } else if (quote) {
      if (character === quote) quote = undefined;
      else token += character;
      started = true;
    } else if (character === '"' || character === "'") {
      quote = character;
      started = true;
    } else if (character === ',' || /\s/u.test(character)) {
      if (started) result.push(token);
      token = '';
      started = false;
    } else {
      token += character;
      started = true;
    }
  }

  if (quote || escaped) return undefined;
  if (started) result.push(token);
  return result;
}
