"""Python implementations used by the shared Bun tests."""

import dataclasses
import os
import platform
import time

__all__ = ["broken", "implementation", "make_label", "process_id", "repeat", "stall"]


@dataclasses.dataclass
class Label:
    label: str


def make_label(value: dict[str, str]) -> Label:
    return Label(value["display_name"].upper())


async def repeat(value: str, count: int) -> list[str]:
    return [value] * count


def implementation() -> str:
    return platform.python_implementation()


def broken() -> None:
    raise ValueError("broken contract")


def process_id() -> int:
    return os.getpid()


def stall() -> None:
    time.sleep(8)
