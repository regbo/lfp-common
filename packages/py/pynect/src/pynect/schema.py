"""Export a Chanx AsyncAPI document from a configured ASGI app."""

import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from chanx.fast_channels.discovery import FastAPIRouteDiscovery
from chanx.fast_channels.views import generate_asyncapi_schema
from chanx.routing.discovery import RouteInfo
from fastapi import FastAPI
from starlette.requests import Request

from pynect._app import load_object


def export_schema(app_target: str, output: Path) -> None:
    """Generate AsyncAPI without starting an HTTP server."""
    app = _schema_host(load_object(app_target))
    request = Request(
        {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.4"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/",
            "raw_path": b"/",
            "root_path": "",
            "query_string": b"",
            "headers": [],
            "client": ("127.0.0.1", 0),
            "server": ("localhost", 80),
            "state": {},
            "app": app,
        }
    )
    schema: dict[str, Any] = generate_asyncapi_schema(request=request, app=app)
    for route, handler in websocket_handlers(app):
        if not handler.get("x_pynect_stream"):
            continue
        for name in (handler["action"], f"{route.consumer.snake_name}_{handler['action']}"):
            operation = schema.get("operations", {}).get(name)
            if not operation:
                continue
            channel = operation["channel"]["$ref"].rsplit("/", 1)[-1]
            if schema["channels"][channel]["address"] == route.channel_path:
                operation["x-pynect-stream"] = True
                break
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(f".{output.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")
    temporary.replace(output)


def _schema_host(app: Any) -> Any:
    """Give a bare Chanx consumer the route metadata its schema generator needs."""
    if hasattr(app, "routes"):
        return app
    consumer = getattr(app, "consumer_class", None)
    if consumer is None:
        return app

    channel_info = getattr(consumer, "_channel_info", {})
    channel_name = channel_info.get("name") or getattr(consumer, "snake_name", None)
    if not isinstance(channel_name, str) or not channel_name:
        raise TypeError("A bare Chanx application must expose a channel name")

    title = getattr(consumer, "name", channel_name)
    description = channel_info.get("description") or ""
    host = FastAPI(title=title, version="1.0.0", description=description)
    host.router.add_websocket_route(f"/ws/{channel_name}", app)
    return host


def websocket_handlers(app: Any) -> Iterator[tuple[RouteInfo, dict[str, Any]]]:
    """Read Chanx's registered request handlers for this application only."""
    for route in FastAPIRouteDiscovery(app).discover_routes():
        for info in getattr(route.consumer, "_MESSAGE_HANDLER_INFO_MAP", {}).values():
            yield route, info


def main() -> None:
    """Console entry point driven by the Node launcher environment."""
    app_target = os.environ.get("PYNECT_APP")
    output = os.environ.get("PYNECT_SCHEMA_PATH")
    if not app_target:
        raise RuntimeError("PYNECT_APP is required")
    if not output:
        raise RuntimeError("PYNECT_SCHEMA_PATH is required")
    export_schema(app_target, Path(output))
