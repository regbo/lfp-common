# Utility map

- `src/pynect/websocket.py`: adapts iterator-annotated Chanx handlers
  before Chanx registers a consumer class.
- `src/pynect/handlers.py`: adapts synchronous and iterator handlers and
  marks their Chanx handler metadata.
- `src/pynect/mcp/`: exposes independent, decorated handlers with the
  official MCP SDK. The decorator supports services without the MCP extra.
- `src/pynect/_asgi.py`: shares WebSocket input, disconnect and shutdown
  between stdio sessions and MCP tool calls.
- `src/pynect/schema.py`: exports Chanx AsyncAPI without starting an HTTP
  listener. `websocket_handlers` reads the app's Chanx route and handler
  metadata for schema export and MCP registration.
- `src/pynect/worker/protocol.py`: validates marker-and-length records
  and serializes complete writes through one lock.
- `src/pynect/worker/stdio.py`: adapts the owning process's stdin and
  stdout to one ASGI WebSocket connection and deterministic shutdown.
- `src/pynect/_app.py`: imports a configured `module:object` application.

Keep application messages, handlers, validation, and routes in the consumer's
Chanx app. Pynect extends Chanx's schema and transport model; it does not define
a parallel RPC protocol.
