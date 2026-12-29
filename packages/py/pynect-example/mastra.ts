#!/usr/bin/env bun
import { readFile } from 'node:fs/promises';
import { createOptionKit } from 'optionkit';
import { runBun } from '../../../scripts/process.js';

const { f, z } = await createOptionKit({
  moduleUrl: import.meta.url,
  fields: {
    baseUrl: { env: 'OPENAI_BASE_URL' },
    model: { env: 'OPENAI_MODEL' },
    tokenFile: { env: 'OPENAI_API_KEY_FILE' },
  },
});

const start = f.command({
  name: 'example:mastra',
  description: 'Start the Pynect weather MCP service and Mastra Studio on loopback.',
})
  .input(z.object({
    baseUrl: z.url({ protocol: /^https?$/u }).optional()
      .describe('OpenAI Responses API base URL, including /v1.'),
    model: z.string().trim().min(1).optional().describe('Model ID accepted by the OpenAI endpoint.'),
    tokenFile: z.string().trim().min(1).optional().describe('Read a token from a file instead of OPENAI_API_KEY.'),
  }))
  .output(z.void())
  .handler(async ({ baseUrl, model, tokenFile }) => {
    const key = tokenFile ? (await readFile(tokenFile, 'utf8')).trim() : process.env.OPENAI_API_KEY;
    if (tokenFile && !key) throw new Error('The OpenAI token file is empty.');
    await runBun(['run', '--parallel', 'mastra:weather', 'mastra:studio'], {
      cwd: import.meta.dir,
      env: { OPENAI_BASE_URL: baseUrl, OPENAI_MODEL: model, OPENAI_API_KEY: key },
      inherit: true,
    });
  });

await start.parseAsync(process.argv);
