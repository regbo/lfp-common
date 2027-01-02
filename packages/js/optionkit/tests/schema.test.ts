import { expect, test } from 'bun:test';
import { z } from 'zod';
import { readEnvironment } from '../src/schema.ts';

const schema = z.object({
  tokenFile: z.string().min(1),
  port: z.coerce.number().int().positive().default(8080),
  peers: z.array(z.string()).default([]),
  debug: z.boolean().default(false),
});

test('explicit inputs win over named and derived variables, then schema defaults apply', () => {
  const env = Object.freeze({ APP_TOKEN_FILE: 'file', LISTEN_PORT: 'invalid', APP_DEBUG: '1', OTHER: 'ignored' });
  const settings = {
    environmentPrefix: 'app', env, fields: { port: { env: 'LISTEN_PORT' }, debug: { env: false } },
  } as const;
  expect(readEnvironment(schema, { ...settings, overrides: { port: 1234 } }))
    .toEqual({ tokenFile: 'file', port: 1234, peers: [], debug: false });
  expect(() => readEnvironment(schema, settings)).toThrow();
});

test('structured values use the CLI decoder and are reread on each call', () => {
  const env = { MY_APP_TOKEN_FILE: 'path', MY_APP_PEERS: 'one, "two words"' };
  const options = { environmentPrefix: 'my-app', env };
  expect(readEnvironment(schema, options).peers).toEqual(['one', 'two words']);
  env.MY_APP_PEERS = '["other"]';
  expect(readEnvironment(schema, options)).toMatchObject({ port: 8080, peers: ['other'] });
  expect(() => readEnvironment(schema, { ...options, overrides: { tokenFile: '' } })).toThrow();
});
