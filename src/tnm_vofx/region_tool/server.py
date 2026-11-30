"""Local-only FastAPI server that Reaper's Lua trigger action calls.

The endpoint is intentionally dumb: it carries no project data in the request.
Python already holds a live reapy connection to the running Reaper instance by
the time this server is up, so the only thing Lua needs to do is wake the dialog.

The port isn't fixed: PREFERRED_PORT is used when it's free on this computer,
otherwise the OS picks any free one. The app publishes the actual port to
Reaper (see reaper_client.publish_trigger_port) and the Lua trigger reads it
from there. The server listens on 127.0.0.1 only, so other computers on the
network can neither reach it nor conflict with it.
"""

import logging
import socket
import threading

import uvicorn
from fastapi import FastAPI, HTTPException

from tnm_vofx.region_tool.bridge import TriggerBridge

logger = logging.getLogger("tnm_vofx.region_tool.server")

HOST = "127.0.0.1"
PREFERRED_PORT = 8765

# Reaper actions the app answers, one per Lua action script
# (reaper_scripts/tnm_trigger_<name>_tool.lua posts to /trigger/<name>).
ACTIONS = ("regions", "breathing")


def create_app(bridge: TriggerBridge) -> FastAPI:
    app = FastAPI(title="tnm-vofx region tool")

    @app.post("/trigger/{action}")
    async def trigger_action(action: str) -> dict:
        if action not in ACTIONS:
            logger.warning("Unknown trigger action %r from Reaper", action)
            raise HTTPException(status_code=404, detail=f"Unknown action {action!r}")
        logger.info("Trigger received from Reaper: %s", action)
        bridge.trigger_received.emit(action)
        return {"status": "ok", "action": action}

    @app.post("/trigger")
    async def trigger() -> dict:
        # The region tool's trigger script from before there were several actions.
        return await trigger_action("regions")

    @app.get("/health")
    async def health() -> dict:
        return {"status": "ok"}

    return app


def bind_free_port(host: str = HOST, preferred: int = PREFERRED_PORT) -> socket.socket:
    """A socket bound to `preferred` if it's free on this computer, else to any free port.

    Bound here (not by uvicorn) so the port is ours the moment we report it.
    No SO_REUSEADDR: on Windows it would let us bind a port another program holds.
    """
    for port in (preferred, 0):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.bind((host, port))
            return sock
        except OSError:
            sock.close()
            if port == 0:
                raise
    raise AssertionError("unreachable")


class ServerHandle:
    """Keeps a reference to the running uvicorn server so the tray app can shut it down cleanly."""

    def __init__(self, server: uvicorn.Server, thread: threading.Thread, port: int) -> None:
        self._server = server
        self._thread = thread
        self.port = port

    def stop(self, timeout: float = 5.0) -> None:
        self._server.should_exit = True
        self._thread.join(timeout=timeout)


def start_server(bridge: TriggerBridge, host: str = HOST, preferred_port: int = PREFERRED_PORT) -> ServerHandle:
    app = create_app(bridge)
    sock = bind_free_port(host, preferred_port)
    port = sock.getsockname()[1]
    # log_config=None: uvicorn's own logging setup uses a console formatter that
    # crashes when there's no console (a windowed Windows app has sys.stdout =
    # None). Its log records go to the app's logging instead (logging_setup.py).
    config = uvicorn.Config(app, host=host, port=port, log_level="warning", log_config=None)
    server = uvicorn.Server(config)

    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, name="tnm-vofx-uvicorn", daemon=True)
    thread.start()

    logger.info("Region tool HTTP server listening on http://%s:%s", host, port)
    return ServerHandle(server, thread, port)
