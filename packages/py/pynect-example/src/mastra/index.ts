import { Mastra } from '@mastra/core';
import { Agent } from '@mastra/core/agent';
import { MCPClient } from '@mastra/mcp';

const mcp = new MCPClient({
  id: 'weather-tools',
  servers: { pynect: { url: new URL('http://127.0.0.1:7778/mcp/') } },
});
const tools = await mcp.listTools();
if (!tools.pynect_get_weather || !tools.pynect_watch_weather) {
  throw new Error('Check the Pynect weather server on port 7778. Both weather tools are required.');
}

// A configured key alone uses Mastra's native OpenAI credential discovery.
// With no configuration, use the unauthenticated local LiteLLM example.
const url = process.env.OPENAI_BASE_URL ?? (process.env.OPENAI_API_KEY ? undefined : 'http://127.0.0.1:4000/v1');
const modelId = process.env.OPENAI_MODEL ?? (url ? 'chatgpt/gpt-6.2-sol' : 'gpt-6.2-sol');

const weather = new Agent({
  id: 'weather',
  name: 'Pynect Weather',
  instructions: `Use the Pynect tools for weather questions. Label all results as simulated.
Use pynect_get_weather for a snapshot and pynect_watch_weather for changes.
For changes, set updates to the requested count (up to ten, default three) and interval to 0.25.
Ask for a location if missing. Report limits and timeouts. Include the location, conditions and temperature.`,
  model: url
    ? { providerId: 'openai', modelId, url, api: 'responses', apiKey: process.env.OPENAI_API_KEY ?? 'local' }
    : `openai/${modelId}`,
  defaultOptions: {
    maxSteps: 5,
    providerOptions: { openai: { reasoningEffort: 'low', store: false } },
  },
  tools,
});

export const mastra = new Mastra({
  agents: { weather },
  server: { host: '127.0.0.1' },
});
