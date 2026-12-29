"""One authenticated Chanx WebSocket per MCP request."""

import asyncio
import json
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from chanx.constants import ENVELOPE_VERSION, MESSAGE_ACTION_COMPLETE
from mcp.server.mcpserver.exceptions import ToolError
from starlette.requests import Request

from pynect._asgi import VirtualWebSocket

if TYPE_CHECKING:
    from ._server import _Tool


def _websocket_scope(request: Request, path: str) -> dict[str, Any]:
    source = request.scope
    root = source.get("app_root_path", "")
    # The MCP mount is a sibling of the WebSocket. Re-enter the host's router
    # with a fresh scope so its middleware and the consumer authenticate normally.
    return {
        "type": "websocket",
        "asgi": source.get("asgi", {"version": "3.0", "spec_version": "2.4"}),
        "http_version": "1.1",
        "scheme": "wss" if source["scheme"] == "https" else "ws",
        "root_path": root,
        "path": root + path,
        "raw_path": (root + path).encode(),
        "query_string": source["query_string"],
        "headers": source["headers"].copy(),
        "client": source.get("client"),
        "server": source.get("server"),
        "subprotocols": [],
        **{key: source[key] for key in ("auth", "user", "session", "state") if key in source},
    }


class ToolConnection(VirtualWebSocket):
    def __init__(self, app: Any, request: Request, tool: "_Tool", arguments: dict[str, Any] | None) -> None:
        self.tool = tool
        self.ref = uuid4().hex
        self.items: list[dict[str, Any]] = []
        self.stop_reason: str | None = None
        self.finished = asyncio.get_running_loop().create_future()
        self.arguments = arguments
        scope = _websocket_scope(request, tool.path)
        scope["extensions"] = {"pynect.mcp": self}
        super().__init__(app, scope)

    def submit(self) -> None:
        """Send the call once the target consumer has authenticated the connection."""
        if self._disconnected:
            return
        self.frame(
            json.dumps(
                {
                    "version": ENVELOPE_VERSION,
                    "ref": self.ref,
                    "action": self.tool.action,
                    "payload": self.arguments,
                }
            )
        )

    async def send(self, message: dict[str, Any]) -> None:
        kind = message["type"]
        if kind == "websocket.close":
            self.disconnect(message.get("code", 1000))
            return
        if kind != "websocket.send" or self.finished.done() or self._disconnected:
            return
        frame = json.loads(message.get("text") or message["bytes"])
        if frame.get("ref") != self.ref:
            return
        match frame["action"]:
            case "error":
                self.finished.set_exception(ToolError("Chanx rejected the request or the handler failed."))
            case action if action == MESSAGE_ACTION_COMPLETE:
                self.stop_reason = "complete"
                self.finished.set_result(None)
            case self.tool.reply:
                self.items.append(frame["payload"])
                if len(self.items) == self.tool.options.max_items:
                    self.stop_reason = "limit"
                    self.finished.set_result(None)
                    # Stop even a synchronous iterator before requesting another item.
                    raise asyncio.CancelledError

    async def result(self) -> dict[str, Any]:
        try:
            done, _ = await asyncio.wait(
                (self.task, self.finished), timeout=self.tool.options.timeout, return_when=asyncio.FIRST_COMPLETED
            )
            if self.finished in done:
                self.finished.result()
            elif self.task in done:
                raise ToolError("WebSocket closed before the handler completed.")
            elif self.tool.options.max_items is not None and self.items:
                self.stop_reason = "timeout"
            else:
                raise ToolError("Tool call timed out.")
        finally:
            await self.stop(1000)

        if self.tool.options.max_items is not None:
            return {"items": self.items, "stop": self.stop_reason}
        if len(self.items) != 1:
            raise ToolError("Expected exactly one reply.")
        return self.items[0]
