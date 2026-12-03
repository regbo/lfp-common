"""Run a Pyduet contract in the selected uv environment."""

import asyncio
import dataclasses
import importlib
import importlib.util
import inspect
import json
import os
import re
import sys
import traceback
from collections.abc import Mapping
from datetime import date
from enum import Enum
from pathlib import Path


def load_module(kind, target):
    sys.path.insert(0, os.getcwd())
    if kind == "module":
        return importlib.import_module(target)
    path = Path(target)
    sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location("_pyduet_contract", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot import Python contract file {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def load_methods(module, names):
    methods = {}
    public_names = getattr(
        module, "__all__", (key for key in vars(module) if not key.startswith("_"))
    )
    for python_name in public_names:
        name = re.sub(
            r"(?<=[a-zA-Z0-9])_([a-z0-9])", lambda match: match[1].upper(), python_name
        )
        if name not in names:
            continue
        method = getattr(module, python_name)
        if callable(method):
            if name in methods:
                raise TypeError(
                    f"Python module {module.__name__} exports multiple functions for {name}"
                )
            methods[name] = method
    missing = sorted(set(names) - methods.keys())
    if missing:
        raise AttributeError(
            f"Python module {module.__name__} is missing functions: {', '.join(missing)}"
        )
    return methods


def to_json(value):
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, date):
        return value.isoformat()
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {
            field.name: getattr(value, field.name)
            for field in dataclasses.fields(value)
        }
    if isinstance(value, Mapping):
        return dict(value)
    if callable(getattr(value, "model_dump", None)) and not isinstance(value, type):
        return value.model_dump(mode="json", by_alias=True)
    raise TypeError(f"{type(value).__name__} cannot be returned as JSON")


async def main(kind, target, output):
    methods = {}
    while line := await asyncio.to_thread(sys.stdin.readline):
        request = json.loads(line)
        try:
            result = None
            if "methods" in request:
                methods = load_methods(load_module(kind, target), request["methods"])
            else:
                result = methods[request["method"]](*request["args"])
                if inspect.isawaitable(result):
                    result = await result
            response = json.dumps(
                {"id": request["id"], "result": result},
                default=to_json,
                allow_nan=False,
            )
        except Exception:  # noqa: BLE001 - Forward contract failures to the Bun test.
            response = json.dumps(
                {"id": request["id"], "error": traceback.format_exc()}
            )
        print(response, file=output, flush=True)


if __name__ == "__main__":
    # Keep stdout from Python code and native extensions out of the reply stream.
    with os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf-8") as replies:
        os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
        asyncio.run(main(*sys.argv[1:], replies))
