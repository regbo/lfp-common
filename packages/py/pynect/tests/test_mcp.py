import asyncio
from collections.abc import AsyncIterator
from typing import Literal

import httpx2
import pytest
from chanx.core.authenticator import BaseAuthenticator
from chanx.core.decorators import channel, ws_handler
from chanx.messages.base import BaseMessage
from fastapi import FastAPI
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client
from pydantic import BaseModel, Field

from pynect import AsyncJsonWebsocketConsumer
from pynect.mcp import mcp_tool, pynect_mcp

URL = "http://localhost:8000/mcp/"


class Query(BaseModel):
    cursor: int = Field(default=0, ge=0, description="Last observed position")


class Request(BaseMessage):
    action: Literal["download"] = "download"
    payload: Query


class Watch(BaseMessage):
    action: Literal["watch"] = "watch"
    payload: Query


class Count(BaseMessage):
    action: Literal["count"] = "count"
    payload: None = None


class Progress(BaseMessage):
    action: Literal["progress"] = "progress"
    payload: Query


class Reply(BaseMessage):
    action: Literal["result"] = "result"
    payload: Query


class Authenticator(BaseAuthenticator):
    async def authenticate(self, scope) -> bool:
        return (b"authorization", b"Bearer fixture") in scope["headers"] and scope["state"]["allow"]


@channel(name="downloads")
class Downloads(AsyncJsonWebsocketConsumer):
    authenticator_class = Authenticator
    closed: list[int] = []
    calls: list[int] = []

    async def post_authentication(self) -> None:
        await self.send_message(Reply(payload=Query(cursor=999)))

    @mcp_tool(read_only=True)
    @ws_handler(output_type=Progress | Reply)
    async def get_download(self, message: Request) -> Reply:
        """Get the next download."""
        self.calls.append(message.payload.cursor)
        await self.send_message(Progress(payload=Query(cursor=10)))
        if message.payload.cursor == 42:
            raise ValueError("private detail")
        return Reply(payload=Query(cursor=message.payload.cursor + 1))

    @mcp_tool(read_only=True, max_items=2, timeout=0.5)
    @ws_handler  # type: ignore  # Chanx declares only coroutine handlers.
    async def watch(self, message: Watch) -> AsyncIterator[Reply]:
        cursor = message.payload.cursor
        try:
            yield Reply(payload=Query(cursor=cursor + 1))
            if cursor == 1:
                await asyncio.Event().wait()
            if cursor == 2:
                while True:
                    cursor += 1
                    yield Reply(payload=Query(cursor=cursor + 1))
        finally:
            self.closed.append(message.payload.cursor)

    @ws_handler
    async def private(self, message: Progress) -> Reply:
        return Reply(payload=message.payload)

    @mcp_tool(read_only=True)
    @ws_handler
    async def count(self, message: Count) -> Reply:
        return Reply(payload=Query(cursor=len(self.calls)))


def host(consumer: type[AsyncJsonWebsocketConsumer] = Downloads, path: str = "/ws/files") -> FastAPI:
    app = FastAPI()
    app.router.add_websocket_route(path, consumer.as_asgi())
    app.mount("/mcp", pynect_mcp(app))
    return app


@pytest.mark.parametrize("modern", [True, False])
def test_tool_discovery_and_dispatch(modern: bool) -> None:
    app = host()
    Downloads.calls.clear()
    Downloads.closed.clear()

    @app.middleware("http")
    async def caller(request, call_next):
        request.state.allow = True
        return await call_next(request)

    async def run():
        async with (
            app.router.lifespan_context(app),
            httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app)) as http,
            streamable_http_client(URL, http_client=http) as streams,
            ClientSession(streams[0], streams[1]) as client,
        ):
            if modern:
                assert "2026-07-28" in (await client.discover()).supported_versions
            else:
                assert (await client.initialize()).protocol_version == "2025-11-25"
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
            assert set(tools) == {"get_download", "watch", "count"}
            assert tools["count"].input_schema["properties"] == {}
            tool = tools["get_download"]
            assert tool.description == "Get the next download."
            assert tool.annotations and tool.annotations.read_only_hint
            assert set(tool.input_schema["properties"]) == {"cursor"}
            assert tool.input_schema["properties"]["cursor"]["minimum"] == 0
            assert tool.output_schema and set(tool.output_schema["properties"]) == {"cursor"}
            stream_schema = tools["watch"].output_schema
            assert stream_schema and set(stream_schema["properties"]) == {"items", "stop"}
            assert stream_schema["properties"]["items"]["maxItems"] == 2

            assert (await client.call_tool("get_download", {})).is_error
            assert Downloads.calls == []
            http.headers["authorization"] = "Bearer fixture"
            assert (await client.call_tool("get_download", {})).structured_content == {"cursor": 1}
            assert (await client.call_tool("get_download", {"cursor": -1})).is_error
            assert Downloads.calls == [0]
            assert (await client.call_tool("count", {})).structured_content == {"cursor": 1}
            error = await client.call_tool("get_download", {"cursor": 42})
            assert error.is_error and "private detail" not in str(error.content)
            for cursor, stop in enumerate(("complete", "timeout", "limit")):
                result = await client.call_tool("watch", {"cursor": cursor})
                assert result.structured_content == {
                    "items": [{"cursor": cursor + 1 + i} for i in range(2 if cursor == 2 else 1)],
                    "stop": stop,
                }
                assert cursor in Downloads.closed

    asyncio.run(run())


def test_incompatible_registrations_fail_at_mount() -> None:
    class Stateful(Downloads):
        mcp_connection_scoped = True

    with pytest.raises(ValueError, match="fixed WebSocket"):
        host(Stateful)
    with pytest.raises(ValueError, match="fixed WebSocket"):
        host(path="/ws/{room}")

    class Unbounded(AsyncJsonWebsocketConsumer):
        @mcp_tool(read_only=True)
        @ws_handler  # type: ignore  # Chanx declares only coroutine handlers.
        async def watch(self, message: Watch) -> AsyncIterator[Reply]:
            yield Reply(payload=message.payload)

    with pytest.raises(ValueError, match="max_items"):
        host(Unbounded)
    app = host()
    with pytest.raises(ValueError, match="Duplicate"):
        app.router.add_websocket_route("/ws/more", Downloads.as_asgi())
        pynect_mcp(app)
