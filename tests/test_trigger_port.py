"""The app's trigger server picks a free port on this computer and tells Reaper about it."""

import socket
import time
from urllib import request

import pytest

from tnm_vofx.region_tool import reaper_client
from tnm_vofx.region_tool.server import bind_free_port, start_server


class _Bridge:
    """Stands in for TriggerBridge (a Qt signal) without needing a QApplication."""

    class _Signal:
        def __init__(self):
            self.actions = []

        def emit(self, action):
            self.actions.append(action)

    def __init__(self):
        self.trigger_received = self._Signal()


def _occupied_port():
    holder = socket.socket()
    holder.bind(("127.0.0.1", 0))
    holder.listen()
    return holder, holder.getsockname()[1]


def test_uses_preferred_port_when_free():
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    free = probe.getsockname()[1]
    probe.close()
    sock = bind_free_port(preferred=free)
    try:
        assert sock.getsockname() == ("127.0.0.1", free)
    finally:
        sock.close()


def test_picks_another_port_when_preferred_is_taken():
    holder, taken = _occupied_port()
    try:
        sock = bind_free_port(preferred=taken)
        try:
            port = sock.getsockname()[1]
            assert port not in (taken, 0)
        finally:
            sock.close()
    finally:
        holder.close()


def test_server_runs_on_the_port_it_reports_even_when_preferred_is_taken():
    holder, taken = _occupied_port()
    bridge = _Bridge()
    handle = start_server(bridge, preferred_port=taken)
    try:
        assert handle.port != taken
        deadline = time.monotonic() + 10
        while True:
            try:
                req = request.Request(f"http://127.0.0.1:{handle.port}/trigger", method="POST")
                with request.urlopen(req, timeout=1) as resp:
                    assert resp.status == 200
                break
            except OSError:
                if time.monotonic() > deadline:
                    raise
                time.sleep(0.1)
        assert bridge.trigger_received.actions == ["regions"]
    finally:
        handle.stop()
        holder.close()


@pytest.fixture
def fake_reaper_ext_state(monkeypatch):
    state: dict = {}
    monkeypatch.setattr(reaper_client, "connect", lambda **kwargs: None)
    monkeypatch.setattr(reaper_client, "_live", lambda: True)
    monkeypatch.setattr(reaper_client.reapy, "get_ext_state", lambda s, k: state.get((s, k), ""))
    monkeypatch.setattr(
        reaper_client.reapy, "set_ext_state", lambda s, k, v, persist=False: state.__setitem__((s, k), v)
    )
    monkeypatch.setattr(reaper_client.reapy, "delete_ext_state", lambda s, k, persist=False: state.pop((s, k)))
    return state


def test_publish_writes_port_to_reaper_global_ext_state(fake_reaper_ext_state):
    assert reaper_client.publish_trigger_port(51234) is True
    assert fake_reaper_ext_state == {("tnm_vofx", "trigger_port"): "51234"}


def test_publish_reports_failure_when_reaper_is_unreachable(monkeypatch):
    def unreachable(**kwargs):
        raise reaper_client.ReaperUnavailableError("no Reaper")

    monkeypatch.setattr(reaper_client, "connect", unreachable)
    assert reaper_client.publish_trigger_port(51234) is False


def test_clear_only_removes_our_own_port(fake_reaper_ext_state):
    reaper_client.publish_trigger_port(51234)
    reaper_client.clear_trigger_port(9999)  # another instance's port: leave it alone
    assert fake_reaper_ext_state == {("tnm_vofx", "trigger_port"): "51234"}
    reaper_client.clear_trigger_port(51234)
    assert fake_reaper_ext_state == {}


def test_each_action_has_its_own_route_and_unknown_ones_are_rejected():
    from fastapi.testclient import TestClient

    from tnm_vofx.region_tool.server import create_app

    bridge = _Bridge()
    client = TestClient(create_app(bridge))
    assert client.post("/trigger/regions").status_code == 200
    assert client.post("/trigger/breathing").status_code == 200
    assert client.post("/trigger").status_code == 200  # older region trigger scripts
    assert client.post("/trigger/nope").status_code == 404
    assert bridge.trigger_received.actions == ["regions", "breathing", "regions"]


def test_server_starts_without_a_console(monkeypatch):
    """A windowed Windows app has no console: sys.stdout/sys.stderr are None (crashed uvicorn's log setup)."""
    monkeypatch.setattr("sys.stdout", None)
    monkeypatch.setattr("sys.stderr", None)
    handle = start_server(_Bridge(), preferred_port=0)
    handle.stop()
