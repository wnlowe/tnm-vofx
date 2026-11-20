"""connect() against a fake Reaper web interface (no live Reaper needed)."""

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from tnm_vofx.region_tool import reaper_client


class FakeReaper:
    """Serves reapy's ext-state GETs and action triggers like Reaper's web interface."""

    def __init__(self, ext_state, starts_bridge=True):
        self.ext_state = dict(ext_state)
        self.starts_bridge = starts_bridge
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
                    if fake.starts_bridge:
                        fake.ext_state["server_port"] = "2306"
                    body = ""
                self.send_response(200)
                self.end_headers()
                self.wfile.write(body.encode())

            def log_message(self, *args):
                pass

        self.server = HTTPServer(("localhost", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base_url = f"http://localhost:{self.server.server_port}/_/"

    def close(self):
        self.server.shutdown()


@pytest.fixture
def fake_reaper(monkeypatch):
    created = []

    def make(ext_state, starts_bridge=True):
        fake = FakeReaper(ext_state, starts_bridge)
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
