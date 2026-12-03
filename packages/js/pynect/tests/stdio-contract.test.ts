import { expect, test } from 'bun:test';
import { PassThrough } from 'node:stream';
import { fileURLToPath } from 'node:url';
import { duet } from 'pyduet';
import { parseWorkerStdioEvent, StdioOutputParser, StdioRecordWriter } from '../src/stdio-protocol.js';

const pythonProject = new URL('../../../py/pynect/', import.meta.url);
const prefix = '@pynect:test-token ';
const frame = { type: 'frame', data: 'café\n☕' } as const;
const close = { type: 'close', code: 1000, reason: 'done' } as const;
const frameRecord = `${prefix}36:{"type":"frame","data":"café\\n☕"}`;
const closeRecord = `${prefix}44:{"type":"close","code":1000,"reason":"done"}`;

duet('stdio wire contract', {
  javascript: { writeRecords, parseRecord },
  python: new URL('tests/fixtures/stdio_protocol.py', pythonProject),
  runtime: { cwd: fileURLToPath(pythonProject), env: { UV_LOCKED: '1' } },
}, api => {
  test('writes compact records in order with UTF-8 byte lengths', async () => {
    expect(await api.writeRecords(prefix, [frame, close])).toBe(frameRecord + closeRecord);
  });

  test('parses frame and close records', async () => {
    expect(await api.parseRecord(prefix, frameRecord)).toEqual(frame);
    expect(await api.parseRecord(prefix, closeRecord)).toEqual(close);
  });

  test('rejects malformed JSON and oversized records', async () => {
    await expect(api.parseRecord(prefix, `${prefix}6:{nope}`)).rejects.toThrow(/malformed/i);
    await expect(api.parseRecord(prefix, `${prefix}16777217:`)).rejects.toThrow(/out-of-range|exceeds/i);
  });

  test('rejects unknown event types', async () => {
    await expect(api.parseRecord(prefix, `${prefix}18:{"type":"mystery"}`)).rejects.toThrow(/unknown/i);
  });
});

async function writeRecords(
  marker: string,
  events: readonly Parameters<StdioRecordWriter['write']>[0][],
): Promise<string> {
  const output = new PassThrough();
  const chunks: Buffer[] = [];
  output.on('data', chunk => { chunks.push(chunk); });
  const writer = new StdioRecordWriter(output, marker);
  await Promise.all(events.map(event => writer.write(event)));
  await writer.end();
  return Buffer.concat(chunks).toString('utf8');
}

function parseRecord(marker: string, record: string) {
  let event: unknown;
  const parser = new StdioOutputParser({
    prefix: marker,
    onEvent: value => { event = value; },
    onOutput: () => undefined,
    onProtocolError: error => { throw error; },
  });
  parser.push(record);
  parser.finish();
  return parseWorkerStdioEvent(event);
}
