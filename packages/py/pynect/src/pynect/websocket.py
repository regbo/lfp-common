"""Chanx WebSocket consumer with transparent iterator handler support."""

from typing import Any, ClassVar

from chanx.core.websocket import ChanxWebsocketConsumerMixin
from chanx.messages.base import BaseMessage
from fast_channels.consumer import AsyncJsonWebsocketConsumer as FastChannelsAsyncJsonWebsocketConsumer
from fast_channels.layers import get_channel_layer
from typing_extensions import TypeVar

from pynect.handlers import _adapt_handler

ReceiveEvent = TypeVar("ReceiveEvent", bound=BaseMessage, default=BaseMessage)


class AsyncJsonWebsocketConsumer(ChanxWebsocketConsumerMixin[ReceiveEvent], FastChannelsAsyncJsonWebsocketConsumer):
    """Adapt iterator-annotated Chanx handlers before Chanx registers them."""

    # Compose the runtime bases directly so stdio applications do not import
    # Chanx's FastAPI documentation package through chanx.fast_channels.
    channel_layer_alias: str  # ty: ignore[incompatible-mutable-override]  # Chanx requires an alias for group sends.
    get_channel_layer = get_channel_layer  # type: ignore[assignment]

    # Consumers that require a persistent session can forbid one-shot tool calls.
    mcp_connection_scoped: ClassVar[bool] = False

    async def websocket_connect(self, message: Any) -> None:
        call = self.scope.get("extensions", {}).get("pynect.mcp")
        if call is not None:
            if call.tool.consumer is not type(self):
                await self.close()
                return
            # The tool call owns this connection. Scope Chanx's class defaults
            # to the instance so ordinary WebSocket connections keep their policy.
            self.cancel_handlers_on_disconnect = True  # ty: ignore[invalid-attribute-access]
            self.camelize = False  # ty: ignore[invalid-attribute-access]
            self.send_completion = True
        await super().websocket_connect(message)
        # Chanx accepts the socket before authentication. A denied connection
        # must never receive a queued tool request.
        if call is not None:
            call.submit()

    def __init_subclass__(cls, **kwargs: Any) -> None:
        for name, handler in tuple(cls.__dict__.items()):
            if hasattr(handler, "_ws_handler_info"):
                setattr(cls, name, _adapt_handler(handler))

        super().__init_subclass__(**kwargs)
