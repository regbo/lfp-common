# Pynect example

This workspace is a small application, not a protocol-only fixture. Python owns
three operations on one Chanx channel:

- `get_weather` returns one simulated weather snapshot.
- `watch_weather` yields a finite stream of weather-change events from an async
  generator.
- `chat` runs SmolLM2 locally in Python and keeps the connection-local
  conversation transcript there. Each prompt and transcript crosses the Pynect
  channel, so the generated client remains the state boundary.

The weather tools generate deterministic synthetic data locally. The optional
Mastra agent sends chat messages and tool results to your configured model.
Replace the functions in
[`domain.py`](src/pynect_example/domain.py) with real application logic while
keeping the transport contract in
[`service.py`](src/pynect_example/service.py).

The service itself does not import FastAPI or any HTTP server. Owned stdio starts
`pynect_example.service:app` directly. The separate
[`server.py`](src/pynect_example/server.py) is the thin HTTP adapter: it adds a
homepage, `/health`, AsyncAPI documentation, and the `/ws/demo` WebSocket route.
Pynect generates the shared TypeScript client in `_generated/pynect-example`.

The stdio worker starts Python through Pyfig's `uv run` path, so uv prepares and
syncs the project environment before Python starts. Run the Bun workspace install
once, then use these commands from `packages/js/pynect`.

Generate or refresh the client:

```sh
bun run example:generate
```

## Owned stdio CLI

Each CLI invocation owns one Python process, communicates through
length-framed stdio records, and tears the process down on completion:

```sh
bun run example:cli -- weather --location "Boston, MA"
bun run example:cli -- watch-weather --location "Boston, MA" --updates 5
bun run example:cli -- chat --name Bun
```

Add `--json` for machine-readable output. `weather` emits one snapshot and
one-shot chat emits the Python-owned transcript. `watch-weather` emits one
NDJSON record per yield, so consumers receive events as Python produces them.
For scripts, supply `--message` to make chat a single turn instead of an
interactive session:

```sh
bun run example:cli -- chat --name Bun --message "What can this service do?" --json
```

Python uses the Transformers text-generation pipeline on CPU with PyTorch and
the 269 MB safetensors checkpoint for `HuggingFaceTB/SmolLM2-135M-Instruct`. Hugging Face's
runtime downloader fetches the tokenizer and model on the first chat and reuses
its local cache afterward. A chat connection starts model loading from
`post_authentication()` and receives typed loading, downloading, and ready
events. The CLI uses those Python events to update one status indicator before
showing the first prompt; generation runs off-loop.
An interactive session keeps one worker, model, transcript, and connection open
and exits with `/exit`, `/quit`, or Ctrl+C.

### Weather over MCP

From the repository root, start the [weather MCP app](src/pynect_example/mcp.py).

```sh
uv run --locked --package pynect-example uvicorn pynect_example.mcp:app --host 127.0.0.1 --port 8000
```

Connect an MCP client to `http://127.0.0.1:8000/mcp/`. Call `get_weather` with
`{"location":"Chicago"}` or `watch_weather` with
`{"location":"Chicago","updates":3,"interval":0.1}`. The latter returns a
bounded list and the reason it ended. The [same consumer](src/pynect_example/service.py)
handles WebSockets at `/ws/demo`. Its chat handler relies on a persistent transcript
and is private to the WebSocket.

### Mastra Studio

Run this from `packages/js/pynect` or `packages/py/pynect-example` after installing
the workspace dependencies. The [Optionkit launcher](mastra.ts) starts Python
and Studio together. You can skip the standalone MCP command above.

```sh
bun run example:mastra
```

Open [Pynect Weather](http://127.0.0.1:4111/agents/weather/threads/new) and ask
“Show me three simulated weather changes in Denver.” Expand the tool call to
see the input, the three observations and the stop reason. Try “What's the
weather in Rome?” for a single snapshot.

The [agent](src/mastra/index.ts) discovers `pynect_get_weather` and
`pynect_watch_weather` from `http://127.0.0.1:7778/mcp/` with Mastra's
`MCPClient.listTools()`. The Python handlers supply the schemas. Each call to
`watch_weather` returns a single batch of up to ten updates within 15 seconds.
Studio streams the agent's answer separately.

The launcher reads `OPENAI_BASE_URL`, `OPENAI_MODEL` and `OPENAI_API_KEY`.
With only an API key, Mastra uses OpenAI directly. With no credentials or base
URL, the demo uses the local LiteLLM proxy at `http://127.0.0.1:4000/v1` and
`chatgpt/gpt-6.2-sol`. The proxy must support the Responses API and tool calls.
Use a model ID from your endpoint's `/v1/models` listing.

Optionkit flags override the corresponding environment variables. For example,
to select another endpoint and model:

```sh
bun run example:mastra -- --base-url http://127.0.0.1:4000/v1 --model chatgpt/gpt-6.2-sol
```

For file-based authentication pass `--token-file <path>` or set
`OPENAI_API_KEY_FILE`. The launcher reads the file at startup and gives it
precedence over `OPENAI_API_KEY`. Set `PORT` to change Studio's port.
Use `bun run example:mastra -- --help` for options. Ctrl+C stops both services.

### Combined example

Run all three patterns over one invocation-owned connection:

```sh
bun run example:local
```

## Web server

Start the same service behind FastAPI and Uvicorn:

```sh
bun run example:serve
```

Open <http://127.0.0.1:7777> for the landing page,
<http://127.0.0.1:7777/health> for the health check, or
<http://127.0.0.1:7777/asyncapi> for generated API documentation. In another
terminal, exercise `/ws/demo` with the same generated client:

```sh
bun run example:remote
```

Set `CHANX_BASE_URL` to connect the remote example to another host. Only the
client options change between [`local.ts`](local.ts) and
[`remote.ts`](remote.ts); both use [`client.ts`](client.ts).
