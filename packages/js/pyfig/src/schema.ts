import { z } from 'zod';

export const DEFAULT_UV = '>=0.10,<1';

export const pyfigOptionsSchema = z.object({
  uv: z.string()
    .trim()
    .min(1, 'uv must not be empty.')
    .default(DEFAULT_UV)
    .describe('uv executable or PEP 440 constraint. Executables take precedence.'),
  python: z.string()
    .min(1, 'python must not be empty.')
    .refine(value => value.trim().length > 0, 'python must not be empty.')
    .optional()
    .describe('Python request passed unchanged to uv when Python is first resolved.'),
  debug: z.boolean()
    .default(false)
    .describe('Write resolution, download, and provisioning diagnostics to stderr.'),
  cwd: z.string()
    .trim()
    .min(1, 'cwd must not be empty.')
    .default(() => globalThis.process?.cwd?.() ?? '.')
    .describe('Directory used for uv project and configuration discovery.'),
  env: z.union([
    z.record(z.string(), z.string().optional()),
    z.string().transform(value => {
      const parsed: unknown = JSON.parse(value);
      return z.record(z.string(), z.string().optional()).parse(parsed);
    }),
  ])
    .optional()
    .describe('Environment overrides used during executable resolution and provisioning.'),
}).readonly().describe('Options for resolving uv and creating a lazy Python runtime context.');

export type PyfigOptions = z.input<typeof pyfigOptionsSchema>;
