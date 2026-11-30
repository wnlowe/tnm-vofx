"""The Reaper trigger scripts compile and do the right thing, run in a real Lua against a fake `reaper`.

Needs the `lupa` package (a Lua runtime for Python); skipped when it isn't installed.
Run with it: uv run --with lupa pytest tests/test_lua_scripts.py
"""

from pathlib import Path

import pytest

lupa = pytest.importorskip("lupa")

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "reaper_scripts"
LUA_FILES = sorted(SCRIPTS_DIR.glob("*.lua"))


def test_there_are_scripts_to_check():
    assert {p.name for p in LUA_FILES} >= {
        "tnm_trigger_common.lua",
        "tnm_trigger_region_tool.lua",
        "tnm_trigger_breathing_tool.lua",
    }


@pytest.mark.parametrize("path", LUA_FILES, ids=lambda p: p.name)
def test_script_compiles(path):
    lua = lupa.LuaRuntime()
    compile_error = lua.eval("function(src, name) local f, err = load(src, '=' .. name); return err end")
    assert compile_error(path.read_text(encoding="utf-8"), path.name) is None


def _run_action(script: str, os_name: str, port: str):
    """Run an action script with a fake `reaper` table. Returns (requested URLs, message boxes)."""
    lua = lupa.LuaRuntime()
    sep = "\\" if os_name.startswith("Win") else "/"
    script_path = sep.join([str(SCRIPTS_DIR), script])
    fake = lua.eval(
        """
        function(script_path, os_name, port)
          local calls = {urls = {}, messages = {}}
          reaper = {
            get_action_context = function() return false, script_path, 0, 0, 0, 0, 0 end,
            GetExtState = function(section, key) return port end,
            GetOS = function() return os_name end,
            ShowMessageBox = function(msg) table.insert(calls.messages, msg) end,
            ExecProcess = function(cmd) table.insert(calls.urls, cmd); return "0\\n" end,
          }
          os.execute = function(cmd) table.insert(calls.urls, cmd); return true, "exit", 0 end
          return calls
        end
        """
    )
    calls = fake(script_path, os_name, port)
    lua.execute(f"dofile({lua.globals().string.format('%q', script_path)})")
    return list(calls.urls.values()), list(calls.messages.values())


@pytest.mark.parametrize("os_name", ["Win64", "macOS-arm64"])
@pytest.mark.parametrize(
    ("script", "action"),
    [("tnm_trigger_region_tool.lua", "regions"), ("tnm_trigger_breathing_tool.lua", "breathing")],
)
def test_action_posts_to_its_route(script, action, os_name):
    urls, messages = _run_action(script, os_name, "8765")
    assert messages == []
    assert len(urls) == 1 and f"http://127.0.0.1:8765/trigger/{action}" in urls[0]


def test_action_says_so_when_the_app_isnt_running():
    urls, messages = _run_action("tnm_trigger_breathing_tool.lua", "Win64", "")
    assert urls == []
    assert len(messages) == 1 and "isn't running" in messages[0]
