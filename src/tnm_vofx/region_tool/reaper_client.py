"""Connection lifecycle for the live reapy link to Reaper.

reapy requires its own small bridge ReaScript installed inside Reaper (see
reaper_setup.py) and Reaper to be running before a connection can succeed.
This app starts before Reaper is necessarily up, and Reaper may be
closed/reopened while this app keeps running, so every call site needs to
tolerate a missing connection rather than crashing the tray app.

reapy itself only connects once, at import time, and never retries. So when
the connection isn't live, connect() re-establishes it: it starts reapy's
bridge inside Reaper over Reaper's web interface (exactly what reapy does at
import), waits for it, then calls reapy.reconnect(). Doing the bridge start
ourselves rather than leaving it to reapy also gives a specific reason when it
fails, and avoids reapy's own unbounded retry when the bridge never comes up
(it re-triggers the action recursively until a RecursionError).
"""

import json
import logging
import time
import warnings
from urllib import request
from urllib.error import URLError

import reapy

logger = logging.getLogger("tnm_vofx.region_tool.reaper_client")

WEB_INTERFACE_PORT = 2307  # reapy.config.WEB_INTERFACE_PORT
_BASE_URL = f"http://localhost:{WEB_INTERFACE_PORT}/_/"
BRIDGE_START_TIMEOUT = 3.0


class ReaperUnavailableError(Exception):
    """Raised whenever Reaper/the reapy bridge isn't reachable.

    Normalizes reapy's own inconsistent failure modes: verified empirically (no
    live Reaper) that reapy does NOT reliably raise its documented
    DisabledDistAPIError/DisconnectedClientError when unreachable -- it can
    instead fail with a plain AttributeError, because `reapy.reascript_api`
    falls back to a stub module missing the real API functions when it can't
    reach Reaper to fetch the API catalog. Every reapy call site in this app
    goes through here so the rest of the codebase only has one exception type
    to handle. The message says why, in terms the user can act on.
    """


def _live() -> bool:
    try:
        _ = reapy.Project().name
        return True
    except Exception:  # noqa: BLE001 -- reapy's failure modes aren't reliably typed, see class docstring above
        return False


def _ext_state(key: str) -> str:
    """Read reapy's ext state through Reaper's web interface ('' if unset)."""
    with request.urlopen(f"{_BASE_URL}GET/EXTSTATE/reapy/{key}", timeout=0.5) as resp:
        text = resp.read().decode("utf-8")
    return text.rstrip("\r\n").split("\t")[-1] if text.count("\t") >= 3 else ""


def connect(bridge_timeout: float = BRIDGE_START_TIMEOUT, start_bridge: bool = True) -> None:
    """Make sure reapy is connected to a running Reaper, (re)connecting if needed.

    start_bridge=False only connects to a bridge that's already running (never
    triggers it or waits), for quick background checks.
    Raises ReaperUnavailableError with a user-facing reason otherwise.
    """
    if _live():
        return

    try:
        server_port = _ext_state("server_port")
    except (URLError, OSError) as exc:
        raise ReaperUnavailableError(
            "Can't reach Reaper. Is it running? (If it is, its reapy web interface on "
            f"port {WEB_INTERFACE_PORT} isn't enabled: run Set up Reaper with Reaper closed.)"
        ) from exc

    if not server_port and not start_bridge:
        raise ReaperUnavailableError("The reapy bridge isn't running in Reaper yet.")
    if not server_port:
        # The bridge isn't running in this Reaper session yet: start it.
        action = _ext_state("activate_reapy_server")
        if not action:
            raise ReaperUnavailableError(
                "Reaper doesn't know about the reapy bridge action. Run Set up Reaper "
                "with Reaper closed, then start Reaper again."
            )
        action = json.loads(action) if action.startswith('"') else action
        logger.info("Starting reapy bridge in Reaper (action %s)", action)
        try:
            request.urlopen(_BASE_URL + action, timeout=1).close()
        except OSError as exc:
            # Reaper answers only once the action has run, which can take a while
            # the first time it loads Python: keep waiting for the bridge below.
            logger.info("Reaper hasn't answered the bridge action yet (%r); waiting", exc)
        deadline = time.monotonic() + bridge_timeout
        while not server_port and time.monotonic() < deadline:
            time.sleep(0.1)
            try:
                server_port = _ext_state("server_port")
            except OSError:  # Reaper busy running the action: try again until the deadline
                pass
        if not server_port:
            raise ReaperUnavailableError(
                "Reaper didn't start the reapy bridge script. If Reaper is showing a message "
                "(for example that a script can't be found), close it and run Set up Reaper again "
                "with Reaper closed. Otherwise Reaper probably isn't loading Python: in Reaper, "
                "check Settings > Plug-ins > ReaScript: Python should show as enabled with the "
                "library Set up Reaper configured."
            )

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            reapy.reconnect()
        except Exception as exc:
            raise ReaperUnavailableError(f"The reapy bridge is running but connecting failed: {exc}") from exc
    if not _live():
        raise ReaperUnavailableError("The reapy bridge is running but Reaper isn't answering through it.")
    logger.info("Connected to Reaper via reapy (server port %s)", server_port)


def connection_problem(bridge_timeout: float = BRIDGE_START_TIMEOUT) -> str | None:
    """None if connected (connecting if needed), else the reason it can't."""
    try:
        connect(bridge_timeout)
        return None
    except ReaperUnavailableError as exc:
        return str(exc)
    except Exception as exc:
        logger.exception("Unexpected error connecting to Reaper")
        return f"Unexpected error connecting to Reaper: {exc!r}"


def is_connected(bridge_timeout: float = BRIDGE_START_TIMEOUT) -> bool:
    return connection_problem(bridge_timeout) is None


# Where the Lua trigger finds this computer's tnm-vofx trigger port. Global
# (not project) ext state, not persisted: it belongs to the running Reaper on
# this computer and disappears when Reaper quits, so a stale port never lingers.
TRIGGER_PORT_SECTION = "tnm_vofx"
TRIGGER_PORT_KEY = "trigger_port"


def publish_trigger_port(port: int) -> bool:
    """Make sure Reaper knows this app's trigger port. Called periodically.

    Only uses an already-running bridge, so it's quick and never blocks on a
    Reaper that isn't set up. Returns whether Reaper now has the port.
    """
    try:
        connect(start_bridge=False)
        if reapy.get_ext_state(TRIGGER_PORT_SECTION, TRIGGER_PORT_KEY) != str(port):
            reapy.set_ext_state(TRIGGER_PORT_SECTION, TRIGGER_PORT_KEY, str(port), persist=False)
            logger.info("Published trigger port %s to Reaper", port)
        return True
    except Exception:  # noqa: BLE001 -- Reaper not running/reachable: try again next time
        return False


def clear_trigger_port(port: int) -> None:
    """On quit: remove the port, so the Lua trigger can say the app isn't running."""
    try:
        if _live() and reapy.get_ext_state(TRIGGER_PORT_SECTION, TRIGGER_PORT_KEY) == str(port):
            reapy.delete_ext_state(TRIGGER_PORT_SECTION, TRIGGER_PORT_KEY, persist=False)
    except Exception:
        logger.debug("Couldn't clear the trigger port in Reaper", exc_info=True)


def current_project() -> "reapy.Project":
    """Return the live, currently-focused Reaper project.

    Raises ReaperUnavailableError if Reaper/the bridge isn't reachable; callers
    (the FastAPI trigger handler, in particular) must catch this and surface a
    clear error rather than let it propagate into Qt code.
    """
    try:
        connect()
    except ReaperUnavailableError:
        raise
    except Exception as exc:
        logger.exception("Unexpected error connecting to Reaper")
        raise ReaperUnavailableError(f"Unexpected error connecting to Reaper: {exc!r}") from exc
    try:
        project = reapy.Project()
        _ = project.name  # force a round trip now so failures surface here, not later
        return project
    except Exception as exc:
        raise ReaperUnavailableError("Reaper is not reachable via reapy") from exc
