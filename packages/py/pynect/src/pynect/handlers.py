"""Iterator adaptation for Pynect consumers."""

import asyncio
import inspect
from collections.abc import AsyncGenerator, AsyncIterator, Generator, Iterator
from functools import wraps
from types import UnionType
from typing import Any, Union, get_args, get_origin, get_type_hints

from chanx.messages.base import BaseMessage
from chanx.messages.outgoing import CompleteMessage

_STREAM_ORIGINS = {AsyncGenerator, AsyncIterator, Generator, Iterator}


def _adapt_handler(handler: Any) -> Any:
    """Adapt synchronous and iterator-annotated Chanx handlers."""
    handler_info = getattr(handler, "_ws_handler_info", None)
    if handler_info is None or handler_info.get("x_pynect_stream"):
        return handler

    original = inspect.unwrap(handler)
    item_type = _stream_item_type(get_type_hints(original).get("return"))
    if item_type is None:
        return _adapt_sync_handler(handler, original)

    declared_output_type = handler_info.get("output_type")
    output_type = (
        item_type if _stream_item_type(declared_output_type) is not None else declared_output_type or item_type
    )
    _validate_output_type(output_type, original.__name__)
    handler_info["output_type"] = output_type
    handler_info["x_pynect_stream"] = True

    @wraps(handler)
    async def forward_stream(*args: Any, **kwargs: Any) -> None:
        result = original(*args, **kwargs)
        if inspect.isawaitable(result):
            result = await result

        consumer = args[0]
        try:
            if isinstance(result, AsyncIterator):
                async for message in result:
                    await consumer.send_message(message)
            elif isinstance(result, Iterator):
                for message in result:
                    await consumer.send_message(message)
                    # Chanx can cancel the handler on disconnect only at a suspension point.
                    await asyncio.sleep(0)
            else:
                raise TypeError(
                    f"Streaming handler {original.__name__} returned {type(result).__name__}, expected an iterator."
                )
        finally:
            await _close_iterator(result)

        if not consumer.should_send_completion:
            await consumer.send_message(CompleteMessage())

    return forward_stream


def _adapt_sync_handler(handler: Any, original: Any) -> Any:
    """Wrap a synchronous handler so Chanx can await it normally."""
    if inspect.iscoroutinefunction(original):
        return handler

    @wraps(handler)
    async def call_sync(*args: Any, **kwargs: Any) -> Any:
        result = original(*args, **kwargs)
        return await result if inspect.isawaitable(result) else result

    return call_sync


async def _close_iterator(iterator: Any) -> None:
    """Deterministically release iterator resources after completion or failure."""
    if close_async := getattr(iterator, "aclose", None):
        await close_async()
    elif close := getattr(iterator, "close", None):
        close()


def _stream_item_type(annotation: Any) -> Any | None:
    origin = get_origin(annotation)
    if origin not in _STREAM_ORIGINS:
        return None
    arguments = get_args(annotation)
    return arguments[0] if arguments else None


def _validate_output_type(output_type: Any, handler_name: str) -> None:
    if isinstance(output_type, list | tuple):
        types = tuple(output_type)
    elif get_origin(output_type) in (UnionType, Union):
        types = get_args(output_type)
    else:
        types = (output_type,)
    if not types or any(not (inspect.isclass(candidate) and issubclass(candidate, BaseMessage)) for candidate in types):
        raise TypeError(f"Streaming handler {handler_name} must yield BaseMessage subclasses.")
