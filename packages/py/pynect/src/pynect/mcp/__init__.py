"""Opt-in MCP tools for request-scoped Chanx handlers."""

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, TypeVar

if TYPE_CHECKING:
    from mcp.server.transport_security import TransportSecuritySettings
    from starlette.applications import Starlette

_Handler = TypeVar("_Handler", bound=Callable)


@dataclass(frozen=True)
class _Options:
    read_only: bool
    max_items: int | None
    timeout: float


def mcp_tool(*, read_only: bool, max_items: int | None = None, timeout: float = 30) -> Callable[[_Handler], _Handler]:
    """Expose one independent request. Iterator handlers require a positive item cap."""
    if not isinstance(read_only, bool):
        raise TypeError("read_only must be a boolean")
    if max_items is not None and (type(max_items) is not int or max_items < 1):
        raise ValueError("max_items must be a positive integer")
    if isinstance(timeout, bool) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be finite and positive")

    def decorate(handler: _Handler) -> _Handler:
        info = getattr(handler, "_ws_handler_info", None)
        if info is None:
            raise TypeError("Place @mcp_tool above @ws_handler")
        info["x_pynect_mcp"] = _Options(read_only, max_items, timeout)
        return handler

    return decorate


def pynect_mcp(app: "Starlette", *, transport_security: "TransportSecuritySettings | None" = None) -> "Starlette":
    """Build a Streamable HTTP subapp after registering the host's WebSocket routes."""
    try:
        from ._server import build_server
    except ModuleNotFoundError as exc:
        if exc.name != "mcp":
            raise
        raise ImportError("Install pynect[mcp] to mount MCP tools") from exc

    return build_server(app, transport_security)


__all__ = ["mcp_tool", "pynect_mcp"]
