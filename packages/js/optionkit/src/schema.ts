import { z } from 'zod';
import {
  decodeStructuredValue, resolveEnvironmentPrefix, structuredValueKind, toEnvironmentKey,
} from './environment.js';

export interface EnvironmentOptions<Schema extends z.ZodObject> {
  environmentPrefix: string;
  fields?: Partial<Record<keyof Schema['shape'], { env?: string | false }>>;
  env?: Readonly<Record<string, string | undefined>>;
  overrides?: Partial<z.input<Schema>>;
}

/** Resolve just the declared fields without loading CLI dependencies or mutating the environment. */
export function readEnvironment<Schema extends z.ZodObject>(
  schema: Schema,
  options: EnvironmentOptions<Schema>,
): z.output<Schema> {
  const prefix = resolveEnvironmentPrefix(options.environmentPrefix, '');
  const env = options.env ?? process.env;
  const overrides: Record<string, unknown> = options.overrides ?? {};
  const entries = Object.keys(schema.shape).map(key => {
    const override = Object.hasOwn(overrides, key) ? overrides[key] : undefined;
    if (override !== undefined) return [key, override];
    const name = options.fields?.[key]?.env ?? prefix + toEnvironmentKey(key);
    const raw = name === false || !Object.hasOwn(env, name) ? undefined : env[name];
    const kind = structuredValueKind(schema.shape[key], z);
    return [key, kind && raw !== undefined ? decodeStructuredValue(raw, kind) : raw];
  });
  return schema.parse(Object.fromEntries(entries));
}
