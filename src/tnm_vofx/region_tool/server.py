"""Local-only FastAPI server that Reaper's Lua trigger action calls.

The endpoint is intentionally dumb: it carries no project data in the request.
Python already holds a live reapy connection to the running Reaper instance by
the time this server is up, so the only thing Lua needs to do is wake the dialog.
"""

import logging
import threading

import uvicorn
from fastapi import FastAPI

from tnm_vofx.region_tool.bridge import TriggerBridge

logger = logging.getLogger("tnm_vofx.region_tool.server")

HOST = "127.0.0.1"
PORT = 8765


def create_app(bridge: TriggerBridge) -> FastAPI:
    app = FastAPI(title="tnm-vofx region tool")

    @app.post("/trigger")
    async def trigger() -> dict:
        bridge.trigger_received.emit()
        return {"status": "ok"}

    @app.get("/health")
    async def health() -> dict:
        return {"status": "ok"}

    return app


class ServerHandle:
    """Keeps a reference to the running uvicorn server so the tray app can shut it down cleanly."""

    def __init__(self, server: uvicorn.Server, thread: threading.Thread) -> None:
        self._server = server
        self._thread = thread

    def stop(self, timeout: float = 5.0) -> None:
        self._server.should_exit = True
        self._thread.join(timeout=timeout)


def start_server(bridge: TriggerBridge, host: str = HOST, port: int = PORT) -> ServerHandle:
    app = create_app(bridge)
    config = uvicorn.Config(app, host=host, port=port, log_level="warning")
    server = uvicorn.Server(config)

    thread = threading.Thread(target=server.run, name="tnm-vofx-uvicorn", daemon=True)
    thread.start()

    logger.info("Region tool HTTP server listening on http://%s:%s", host, port)
    return ServerHandle(server, thread)
