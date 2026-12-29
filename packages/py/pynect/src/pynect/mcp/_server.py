"""Expose registered Chanx payloads as functions for the official MCP SDK."""

import inspect
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any, Literal, cast, get_args, get_type_hints

from chanx.messages.base import BaseMessage
from chanx.routing.discovery import RouteInfo
from mcp import types
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel, Field, create_model
from pydantic_core import to_jsonable_python
from starlette.applications import Starlette

from pynect.mcp import _Options
from pynect.mcp._call import ToolConnection
from pynect.schema import websocket_handlers
from pynect.websocket import AsyncJsonWebsocketConsumer


@dataclass(frozen=True)
class _Tool:
    path: str
    consumer: type
    action: str
    reply: str
    options: _Options


def _payload(message: type[BaseMessage], name: str) -> type[BaseModel] | None:
    if not inspect.isclass(message) or not issubclass(message, BaseMessage):
        raise TypeError(f"{name} requires one declared Chanx request and reply type")
    model = message.model_fields["payload"].annotation
    if model is type(None):
        return None
    if not inspect.isclass(model) or not issubclass(model, BaseModel) or model.__pydantic_root_model__:
        raise TypeError(f"{name} requires object model payloads")
    return model


def _register(server: MCPServer, app: Starlette, route: RouteInfo, info: dict[str, Any], options: _Options) -> None:
    consumer = cast(type[AsyncJsonWebsocketConsumer], route.consumer)
    name = info["action"]
    if route.path_params or consumer.default_topic or consumer.mcp_connection_scoped:
        raise ValueError(f"{name} needs an independent request on a fixed WebSocket route")
    if consumer.discriminator_field != "action":
        raise ValueError(f"{name} requires the Chanx action discriminator")
    if bool(info.get("x_pynect_stream")) != (options.max_items is not None):
        raise ValueError(f"{name} requires max_items exactly when it returns an iterator")
    payload = _payload(info["input_type"], name)
    handler = getattr(consumer, info["method_name"])
    # Chanx may advertise extra events alongside the actual return value.
    response = info["output_type"]
    if not info.get("x_pynect_stream") and not inspect.isclass(response):
        response = get_type_hints(inspect.unwrap(handler)).get("return") or response
    output = _payload(response, name)
    if output is None:
        raise TypeError(f"{name} needs a declared result payload")
    (reply,) = get_args(response.model_fields["action"].annotation)
    tool = _Tool(route.path, consumer, info["message_action"], reply, options)
    if options.max_items is not None:
        item_list = list[output]  # ty: ignore[invalid-type-form]  # The handler defines its item model at runtime.
        output = create_model(
            f"{name}Result",
            items=(item_list, Field(max_length=options.max_items)),
            stop=(Literal["complete", "limit", "timeout"], ...),
        )

    async def call(mcp_context: Context, **arguments: Any) -> Any:
        request = mcp_context.request_context.request
        if request is None:
            raise RuntimeError("MCP calls require an HTTP request")
        connection = ToolConnection(app, request, tool, to_jsonable_python(arguments) if payload else None)
        return await connection.result()

    # Give the SDK the payload's keyword arguments and result model. It owns
    # schema generation, argument validation, structured results and legacy clients.
    call.__name__ = name
    parameters = [inspect.Parameter("mcp_context", inspect.Parameter.KEYWORD_ONLY, annotation=Context)]
    for key, field in (payload.model_fields if payload else {}).items():
        parameters.append(
            inspect.Parameter(key, inspect.Parameter.KEYWORD_ONLY, annotation=field.annotation, default=field)
        )
    cast(Any, call).__signature__ = inspect.Signature(parameters, return_annotation=output)
    server.add_tool(
        call,
        name=name,
        description=info["description"] or inspect.getdoc(handler) or info["summary"] or name,
        annotations=types.ToolAnnotations(read_only_hint=options.read_only),
        structured_output=True,
    )


def build_server(app: Starlette, transport_security: TransportSecuritySettings | None) -> Starlette:
    server = MCPServer(name=getattr(app, "title", "Pynect"))
    names: set[str] = set()
    for route, info in websocket_handlers(app):
        if not (options := info.get("x_pynect_mcp")):
            continue
        name = info["action"]
        if route.topic or not issubclass(route.consumer, AsyncJsonWebsocketConsumer):
            raise TypeError(f"{name} requires a Pynect consumer")
        if name in names:
            raise ValueError(f"Duplicate MCP tool {name!r}")
        _register(server, app, route, info, options)
        names.add(name)

    child = server.streamable_http_app(
        streamable_http_path="/",
        stateless_http=True,
        json_response=True,
        json_cancel_on_disconnect=True,
        transport_security=transport_security,
    )
    # Starlette only starts the root application's lifespan.
    parent_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(host: Starlette) -> AsyncGenerator[Any]:
        async with parent_lifespan(host) as state, child.router.lifespan_context(child):
            yield state

    app.router.lifespan_context = lifespan
    return child
