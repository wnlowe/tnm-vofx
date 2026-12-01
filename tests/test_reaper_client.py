"""connect() against a fake Reaper web interface (no live Reaper needed)."""

import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from tnm_vofx.region_tool import reaper_client


class FakeReaper:
    """Serves reapy's ext-state GETs and action triggers like Reaper's web interface."""

    def __init__(self, ext_state, starts_bridge=True, action_delay=0.0):
        self.ext_state = dict(ext_state)
        self.starts_bridge = starts_bridge
        self.action_delay = action_delay  # Reaper answers an action only after running it
        self.actions_run = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                path = self.path.removeprefix("/_/")
                if path.startswith("GET/EXTSTATE/reapy/"):
                    key = path.rsplit("/", 1)[-1]
                    body = f"EXTSTATE\treapy\t{key}\t{fake.ext_state.get(key, '')}\n"
                else:
                    fake.actions_run.append(path)
                    time.sleep(fake.action_delay)
                    if fake.starts_bridge:
                        fake.ext_state["server_port"] = "2306"
                    body = ""
                self.send_response(200)
                self.end_headers()
                self.wfile.write(body.encode())

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("localhost", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base_url = f"http://localhost:{self.server.server_port}/_/"

    def close(self):
        self.server.shutdown()


@pytest.fixture
def fake_reaper(monkeypatch):
    created = []

    def make(ext_state, starts_bridge=True, action_delay=0.0):
        fake = FakeReaper(ext_state, starts_bridge, action_delay)
        created.append(fake)
        monkeypatch.setattr(reaper_client, "_BASE_URL", fake.base_url)
        return fake

    live = {"value": False}
    monkeypatch.setattr(reaper_client, "_live", lambda: live["value"])
    monkeypatch.setattr(reaper_client.reapy, "reconnect", lambda: live.update(value=True))
    yield make
    for fake in created:
        fake.close()


def test_reaper_not_running(monkeypatch):
    monkeypatch.setattr(reaper_client, "_live", lambda: False)
    monkeypatch.setattr(reaper_client, "_BASE_URL", "http://localhost:1/_/")
    assert "Can't reach Reaper" in reaper_client.connection_problem()


def test_setup_not_applied(fake_reaper):
    fake_reaper({})
    assert "doesn't know about the reapy bridge action" in reaper_client.connection_problem()


def test_python_not_loading_in_reaper(fake_reaper):
    fake = fake_reaper({"activate_reapy_server": '"_RSabc"'}, starts_bridge=False)
    problem = reaper_client.connection_problem(bridge_timeout=0.3)
    assert "probably isn't loading Python" in problem
    assert fake.actions_run == ["_RSabc"]  # triggered exactly once, no retry storm


def test_starts_bridge_then_reconnects(fake_reaper):
    fake = fake_reaper({"activate_reapy_server": '"_RSabc"'})
    assert reaper_client.connection_problem() is None
    assert fake.actions_run == ["_RSabc"]


def test_bridge_already_running_just_reconnects(fake_reaper):
    fake = fake_reaper({"activate_reapy_server": '"_RSabc"', "server_port": "2306"})
    assert reaper_client.connection_problem() is None
    assert fake.actions_run == []


def test_slow_answer_to_the_bridge_action_still_connects(fake_reaper):
    # Reaper answers the action request only once the script has run, which can
    # take longer than the request's 1 s timeout the first time it loads Python.
    fake = fake_reaper({"activate_reapy_server": '"_RSabc"'}, action_delay=1.5)
    assert reaper_client.connection_problem(bridge_timeout=3.0) is None
    assert fake.actions_run == ["_RSabc"]


def test_no_answer_to_the_bridge_action_gives_a_reason(fake_reaper):
    fake_reaper({"activate_reapy_server": '"_RSabc"'}, starts_bridge=False, action_delay=1.5)
    problem = reaper_client.connection_problem(bridge_timeout=0.5)
    assert "didn't start the reapy bridge script" in problem


def test_current_project_turns_unexpected_errors_into_unavailable(monkeypatch):
    def broken(*args, **kwargs):
        raise TimeoutError("timed out")

    monkeypatch.setattr(reaper_client, "connect", broken)
    with pytest.raises(reaper_client.ReaperUnavailableError, match="TimeoutError"):
        reaper_client.current_project()
