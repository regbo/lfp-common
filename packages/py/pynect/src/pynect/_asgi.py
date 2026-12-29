"""Shared lifetime of an in-process ASGI WebSocket."""

import asyncio
from contextlib import suppress
from typing import Any


class VirtualWebSocket:
    def __init__(self, app: Any, scope: dict[str, Any]) -> None:
        self._incoming: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._incoming.put_nowait({"type": "websocket.connect"})
        self._disconnected = False
        self.task = asyncio.create_task(app(scope, self.receive, self.send))

    async def send(self, message: dict[str, Any]) -> None:
        raise NotImplementedError

    async def receive(self) -> dict[str, Any]:
        """Return the next virtual WebSocket input event."""
        return await self._incoming.get()

    def frame(self, data: str) -> None:
        """Deliver one opaque Chanx text frame to the application."""
        if self._disconnected:
            raise RuntimeError("received a frame after the virtual connection closed")
        self._incoming.put_nowait({"type": "websocket.receive", "text": data})

    def disconnect(self, code: int) -> None:
        """Deliver at most one ASGI disconnect event."""
        if self._disconnected:
            return
        self._disconnected = True
        self._incoming.put_nowait({"type": "websocket.disconnect", "code": code})

    async def stop(self, code: int) -> None:
        """Let the app observe disconnect, then cancel a task that does not stop."""
        self.disconnect(code)
        if not self.task.done():
            try:
                await asyncio.wait_for(asyncio.shield(self.task), timeout=0.25)
            except TimeoutError:
                self.task.cancel()
        with suppress(asyncio.CancelledError):
            await self.task
