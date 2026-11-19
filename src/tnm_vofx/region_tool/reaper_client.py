"""Connection lifecycle for the live reapy link to Reaper.

reapy requires its own small bridge ReaScript installed inside Reaper (see
scripts/install_reapy_bridge.py) and Reaper to be running before a connection
can succeed. This app starts before Reaper is necessarily up, and Reaper may be
closed/reopened while this app keeps running, so every call site needs to
tolerate a missing connection rather than crashing the tray app.
"""

import logging

import reapy

logger = logging.getLogger("tnm_vofx.region_tool.reaper_client")


class ReaperUnavailableError(Exception):
    """Raised whenever Reaper/the reapy bridge isn't reachable.

    Normalizes reapy's own inconsistent failure modes: verified empirically (no
    live Reaper) that reapy does NOT reliably raise its documented
    DisabledDistAPIError/DisconnectedClientError when unreachable -- it can
    instead fail with a plain AttributeError, because `reapy.reascript_api`
    falls back to a stub module missing the real API functions when it can't
    reach Reaper to fetch the API catalog. Every reapy call site in this app
    goes through here so the rest of the codebase only has one exception type
    to handle.
    """


def is_connected() -> bool:
    try:
        _ = reapy.Project().name
        return True
    except Exception:  # noqa: BLE001 -- reapy's failure modes aren't reliably typed, see class docstring above
        return False


def current_project() -> "reapy.Project":
    """Return the live, currently-focused Reaper project.

    Raises ReaperUnavailableError if Reaper/the bridge isn't reachable; callers
    (the FastAPI trigger handler, in particular) must catch this and surface a
    clear error rather than let it propagate into Qt code.
    """
    try:
        project = reapy.Project()
        _ = project.name  # force a round trip now so failures surface here, not later
        return project
    except Exception as exc:
        raise ReaperUnavailableError("Reaper is not reachable via reapy") from exc
