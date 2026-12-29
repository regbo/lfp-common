"""Local weather tools backed by the same consumer as the stdio example."""

from fastapi import FastAPI
from pynect.mcp import pynect_mcp

from pynect_example.service import app as service

app = FastAPI(title="Pynect weather")
app.router.add_websocket_route("/ws/demo", service)
app.mount("/mcp", pynect_mcp(app))
