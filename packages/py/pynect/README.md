# pynect

`pynect` is Pynect's Python package. It exports Chanx AsyncAPI schemas,
adds an iterator-aware server consumer, and runs Python-owned Chanx applications
inside Pynect's one-owner stdio worker.

## Install

```sh
uv add pynect
```

Configure the ASGI application in the owning Python project:

```toml
[tool.pynect]
app = "server:app"
```

## Server iterators

Subclass Pynect's consumer, use Chanx's standard `ws_handler`, and annotate an
iterator return type. Pynect forwards each item and emits Chanx's protocol-level
`complete` frame when the iterator exits normally.

```py
from collections.abc import AsyncIterator
from chanx.core.decorators import ws_handler
from pynect import AsyncJsonWebsocketConsumer

class CatalogConsumer(AsyncJsonWebsocketConsumer):
    @ws_handler
    async def watch(self, message: WatchRequest) -> AsyncIterator[WatchResponse]:
        yield WatchResponse(payload=message.payload)
```

The Pynect consumer also accepts synchronous handlers and synchronous
`Iterator[Response]` streams. Async handlers continue to use Chanx unchanged.
Chanx's annotations currently type handlers as async-only, so place a portable
ignore on synchronous decorator applications:

```py
# Chanx types handlers as async; Pynect adapts synchronous callables.
@ws_handler  # type: ignore
def watch_sync(self, message: WatchRequest) -> Iterator[WatchResponse]:
    yield WatchResponse(payload=message.payload)
```

Pynect closes server iterators deterministically after normal completion,
early return, iteration failure, send failure, or handler cancellation. Normal
completion emits `complete`; failures remain Chanx handler errors.

## MCP tools

Install the optional server dependencies with `uv add 'pynect[mcp]'`.
Register WebSocket routes first, then mount the MCP app once before startup.
Use the trailing slash in the client URL, for example `http://127.0.0.1:8000/mcp/`.

```py
from collections.abc import AsyncIterator
from chanx.core.decorators import channel, ws_handler
from fastapi import FastAPI
from pynect import AsyncJsonWebsocketConsumer
from pynect.mcp import mcp_tool, pynect_mcp

@channel(name="catalog")
class CatalogConsumer(AsyncJsonWebsocketConsumer):
    @mcp_tool(read_only=True)
    @ws_handler
    async def get_product(self, message: ProductRequest) -> ProductReply:
        """Get one product by SKU."""
        return ProductReply(payload=await lookup(message.payload))

    @mcp_tool(read_only=True, max_items=20, timeout=5)
    @ws_handler
    async def watch(self, message: WatchRequest) -> AsyncIterator[WatchReply]:
        """Collect up to 20 changes after a cursor within five seconds."""
        async for change in changes_after(message.payload.cursor):
            yield WatchReply(payload=change)

app = FastAPI()
app.router.add_websocket_route("/ws/catalog", CatalogConsumer.as_asgi())
app.mount("/mcp", pynect_mcp(app))
```

For a runnable service with message types, see the [weather example](https://github.com/regbo/lfp-common/tree/main/packages/py/pynect-example#weather-over-mcp).
The official Python MCP SDK handles Streamable HTTP, modern `server/discover`
and legacy `initialize`. Start the host's ASGI lifespan to run the SDK.

Only decorated handlers appear in `tools/list`. Chanx supplies the operation
name, description and message types. The description falls back to the
handler's docstring. Use Pydantic object models for both payloads. A request
with payload `{"sku":"A12"}` takes the tool argument `sku` directly. A request
with `payload: None = None` takes an empty arguments object. Pynect
supplies the Chanx action and correlation reference. The SDK advertises the
input and output schemas and the `readOnlyHint` annotation.

- A single reply returns its payload as structured content. If the handler
  also sends progress events, annotate the method with the final reply type.
  Only a matching reply from that invocation contributes to the result.
- An iterator requires a server-side `max_items` cap and returns
  `{"items":[...],"stop":"complete"}`. The other stop reasons are `limit`
  and `timeout`. A limit means the last item reached the cap. The timeout
  defaults to 30 seconds. A timeout before any reply or a handler error
  fails the call. For resumable streams, include a cursor in each item
  and accept it on the next request.
- Each call opens an in-process WebSocket through the host app using the
  caller's headers, query, identity and state. Chanx authenticates before
  dispatch. Protect the HTTP mount with your application's access controls
  for discovery as well as calls. For remote hosts, pass the SDK's
  `TransportSecuritySettings` as `transport_security` to allow your host
  and origins. The SDK defaults to loopback.
- Opt in only independent operations on fixed paths. Leave stateful chat
  private or set `mcp_connection_scoped = True` on the consumer to reject
  accidental exposure at startup. Duplicate tool names, parameterized routes,
  topic subscriptions and ambiguous reply types also fail at registration.

## Owned stdio transport

The JavaScript `startWorker()` launcher owns the Python process and sends
byte-length-delimited events over stdin. Python multiplexes response events with
ordinary stdout and forwards stderr separately. The random per-process marker
lets Pynect preserve binary application output without requiring it to end with
a newline. There is no socket endpoint, shared mode, endpoint
discovery, stale-endpoint cleanup, or parent-PID polling.

MIT licensed.
