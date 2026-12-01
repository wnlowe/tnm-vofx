import importlib.util
import io
import sys
import tarfile
from pathlib import Path

import pytest

from tnm_vofx.reaper_setup import (
    PythonRuntime,
    ReaperSetupError,
    check_setup,
    configure_reaper,
    find_registered_action,
    install_bundled_runtime,
    register_lua_action,
)


def test_registers_new_action(tmp_path):
    script = tmp_path / "trigger.lua"
    script.write_text("-- lua", encoding="utf-8")

    action_id = register_lua_action(tmp_path, script)

    assert action_id.startswith('"_RS')
    kb_ini = (tmp_path / "reaper-kb.ini").read_text(encoding="utf-8")
    assert str(script.resolve()) in kb_ini
    assert 'Custom: trigger.lua' in kb_ini


def test_backs_up_existing_kb_ini_before_writing(tmp_path):
    kb_ini = tmp_path / "reaper-kb.ini"
    kb_ini.write_text("SCR 4 0 RSexisting \"Custom: other.lua\" /some/other.lua\n", encoding="utf-8")
    original_content = kb_ini.read_text(encoding="utf-8")

    script = tmp_path / "trigger.lua"
    script.write_text("-- lua", encoding="utf-8")
    register_lua_action(tmp_path, script)

    before_backup = tmp_path / "reaper-kb.ini.before-tnm-vofx.bak"
    recent_backup = tmp_path / "reaper-kb.ini.bak"
    assert before_backup.read_text(encoding="utf-8") == original_content
    assert recent_backup.read_text(encoding="utf-8") == original_content

    # A second registration shouldn't clobber the "before we ever touched it" backup.
    script2 = tmp_path / "trigger2.lua"
    script2.write_text("-- lua", encoding="utf-8")
    register_lua_action(tmp_path, script2)
    assert before_backup.read_text(encoding="utf-8") == original_content


def test_registering_twice_is_idempotent(tmp_path):
    script = tmp_path / "trigger.lua"
    script.write_text("-- lua", encoding="utf-8")

    first_id = register_lua_action(tmp_path, script)
    second_id = register_lua_action(tmp_path, script)

    assert first_id == second_id
    kb_ini = (tmp_path / "reaper-kb.ini").read_text(encoding="utf-8")
    assert kb_ini.count(str(script.resolve())) == 1


def test_appends_without_corrupting_existing_lines_missing_trailing_newline(tmp_path):
    kb_ini = tmp_path / "reaper-kb.ini"
    kb_ini.write_text("SCR 4 0 RSexisting \"Custom: other.lua\" /some/other.lua", encoding="utf-8")

    script = tmp_path / "trigger.lua"
    script.write_text("-- lua", encoding="utf-8")
    register_lua_action(tmp_path, script)

    lines = kb_ini.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert lines[0].endswith("/some/other.lua")


def test_raises_when_script_missing(tmp_path):
    with pytest.raises(FileNotFoundError):
        register_lua_action(tmp_path, tmp_path / "does_not_exist.lua")


# --- bundled runtime + full configure ---------------------------------------

def _lib_name() -> str:
    if sys.platform == "darwin":
        return "lib/libpython3.12.dylib"
    if sys.platform.startswith("win"):
        return "python312.dll"
    return "lib/libpython3.12.so"


def _real_reapy_file(module: str) -> Path:
    """Source file of the pinned reapy version, without running it."""
    return Path(importlib.util.find_spec(module).origin)


REAL_ACTIVATE = _real_reapy_file("reapy.reascripts.activate_reapy_server")
REAL_SERVER = _real_reapy_file("reapy.tools.network.server")


def _make_runtime_tarball(path, payload=b"x"):
    site = "reaper-python/lib/python3.12/site-packages/reapy"
    files = {
        f"reaper-python/{_lib_name()}": payload,
        f"{site}/reascripts/activate_reapy_server.py": REAL_ACTIVATE.read_bytes(),
        f"{site}/tools/network/server.py": REAL_SERVER.read_bytes(),
    }
    with tarfile.open(path, "w:gz") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return path


def test_install_bundled_runtime_extracts_and_locates(tmp_path):
    tarball = _make_runtime_tarball(tmp_path / "rt.tar.gz")
    runtime = install_bundled_runtime(tarball, tmp_path / "appdata")

    assert runtime.shared_library.is_file()
    assert "reaper-python" in runtime.shared_library.parts
    assert runtime.activate_script.name == "activate_reapy_server.py"
    assert bridge_is_local_only(runtime.activate_script) is True  # patched on install


def test_install_bundled_runtime_reextracts_only_when_tarball_changes(tmp_path):
    dest = tmp_path / "appdata"
    # Built once and reused: rebuilding embeds a new gzip timestamp, i.e. a different tarball.
    tarball_v1 = _make_runtime_tarball(tmp_path / "a.tar.gz", b"v1")
    runtime = install_bundled_runtime(tarball_v1, dest)
    stray = runtime.shared_library.parent / "stray.txt"
    stray.write_text("left alone", encoding="utf-8")

    install_bundled_runtime(tarball_v1, dest)
    assert stray.exists()  # same tarball: not re-extracted

    runtime = install_bundled_runtime(_make_runtime_tarball(tmp_path / "a.tar.gz", b"v2"), dest)
    assert not stray.exists()  # new tarball: replaced cleanly
    assert runtime.shared_library.read_bytes() == b"v2"


def test_install_bundled_runtime_missing_tarball(tmp_path):
    with pytest.raises(ReaperSetupError):
        install_bundled_runtime(tmp_path / "nope.tar.gz", tmp_path / "appdata")


def test_configure_reaper_writes_all_config(tmp_path):
    resource = tmp_path / "REAPER"
    resource.mkdir()
    (resource / "reaper.ini").write_text("[reaper]\ncsurf_cnt=0\n", encoding="utf-8")
    lib = tmp_path / "rt" / "lib" / "libpython3.12.dylib"
    lib.parent.mkdir(parents=True)
    lib.write_bytes(b"x")
    activate = tmp_path / "rt" / "activate_reapy_server.py"
    activate.write_text("# reapy", encoding="utf-8")

    result = configure_reaper(resource, PythonRuntime(lib, activate))

    ini = (resource / "reaper.ini").read_text(encoding="utf-8")
    assert "reascript=1" in ini
    assert f"pythonlibpath64={lib.parent}" in ini
    assert "pythonlibdll64=libpython3.12.dylib" in ini
    assert "HTTP 0 2307" in ini
    kb = (resource / "reaper-kb.ini").read_text(encoding="utf-8")
    assert str(activate.resolve()) in kb
    assert "tnm_trigger_region_tool.lua" in kb
    assert "tnm_trigger_breathing_tool.lua" in kb
    assert "tnm_trigger_common.lua" not in kb  # a helper, not an action
    extstate = (resource / "reaper-extstate.ini").read_text(encoding="utf-8")
    assert "activate_reapy_server" in extstate
    assert result.trigger_action_id.startswith('"_RS')
    assert set(result.trigger_action_ids) == {"Name Regions", "Breathing"}

    # Re-running doesn't duplicate anything.
    configure_reaper(resource, PythonRuntime(lib, activate))
    kb_again = (resource / "reaper-kb.ini").read_text(encoding="utf-8")
    assert kb_again.count("SCR 4 0") == 3
    assert (resource / "reaper.ini").read_text(encoding="utf-8").count("HTTP 0 2307") == 1


def test_configure_reaper_rejects_non_reaper_folder(tmp_path):
    with pytest.raises(ReaperSetupError):
        configure_reaper(tmp_path, PythonRuntime(tmp_path / "lib", tmp_path / "a.py"))


# --- paths with spaces (macOS ~/Library/Application Support) ----------------

def test_path_with_spaces_is_quoted(tmp_path):
    folder = tmp_path / "Application Support" / "tnm-vofx"
    folder.mkdir(parents=True)
    script = folder / "activate_reapy_server.py"
    script.write_text("#", encoding="utf-8")

    (tmp_path / "REAPER").mkdir()
    action_id = register_lua_action(tmp_path / "REAPER", script)

    line = (tmp_path / "REAPER" / "reaper-kb.ini").read_text(encoding="utf-8").strip()
    assert line.endswith(f'"{script.resolve()}"')
    assert find_registered_action(tmp_path / "REAPER", script) == action_id


def test_script_inside_scripts_folder_is_registered_relative(tmp_path):
    resource = tmp_path / "REAPER"
    script = resource / "Scripts" / "tnm-vofx" / "tnm_trigger_region_tool.lua"
    script.parent.mkdir(parents=True)
    script.write_text("--", encoding="utf-8")

    register_lua_action(resource, script)

    line = (resource / "reaper-kb.ini").read_text(encoding="utf-8").strip()
    assert line.split(" ")[-1] == str(Path("tnm-vofx") / "tnm_trigger_region_tool.lua")


def test_old_unquoted_entry_is_repaired_keeping_action_id(tmp_path):
    resource = tmp_path / "REAPER"
    resource.mkdir()
    folder = tmp_path / "Application Support"
    folder.mkdir()
    script = folder / "activate_reapy_server.py"
    script.write_text("#", encoding="utf-8")
    kb = resource / "reaper-kb.ini"
    kb.write_text(
        'KEY 1 2 3 0\n'
        f'SCR 4 0 RSoldcode "Custom: activate_reapy_server.py" {script.resolve()}\n',
        encoding="utf-8",
    )

    action_id = register_lua_action(resource, script)

    assert action_id == '"_RSoldcode"'
    lines = kb.read_text(encoding="utf-8").splitlines()
    assert lines == [
        "KEY 1 2 3 0",
        f'SCR 4 0 RSoldcode "Custom: activate_reapy_server.py" "{script.resolve()}"',
    ]


def test_stale_entry_from_another_user_is_repointed(tmp_path):
    # Reaper settings copied from another machine: the bridge action points at
    # that user's home folder, which doesn't exist here.
    resource = tmp_path / "REAPER"
    resource.mkdir()
    script = tmp_path / "rt" / "activate_reapy_server.py"
    script.parent.mkdir()
    script.write_text("#", encoding="utf-8")
    stale = tmp_path / "someone-else" / "activate_reapy_server.py"
    kb = resource / "reaper-kb.ini"
    kb.write_text(f'SCR 4 0 RSstale "Custom: activate_reapy_server.py" "{stale}"\n', encoding="utf-8")

    action_id = register_lua_action(resource, script)

    assert action_id == '"_RSstale"'  # keeps the id, so shortcuts and old ext state still work
    assert kb.read_text(encoding="utf-8").splitlines() == [
        f'SCR 4 0 RSstale "Custom: activate_reapy_server.py" {script.resolve()}'
    ]


def test_stale_duplicate_beside_current_entry_is_repointed(tmp_path):
    # What an older setup left behind: the stale entry plus a new one it added.
    resource = tmp_path / "REAPER"
    resource.mkdir()
    (resource / "reaper.ini").write_text("[reaper]\ncsurf_cnt=0\n", encoding="utf-8")
    lib = tmp_path / "rt" / "lib" / "libpython3.12.dylib"
    lib.parent.mkdir(parents=True)
    lib.write_bytes(b"x")
    script = tmp_path / "rt" / "activate_reapy_server.py"
    script.write_text("#", encoding="utf-8")
    stale = tmp_path / "someone-else" / "activate_reapy_server.py"
    kb = resource / "reaper-kb.ini"
    kb.write_text(
        f'SCR 4 0 RSstale "Custom: activate_reapy_server.py" "{stale}"\n'
        f'SCR 4 0 RScurrent "Custom: activate_reapy_server.py" "{script.resolve()}"\n',
        encoding="utf-8",
    )

    status = {i.label: i.ok for i in check_setup(resource, reaper_running=False, connected=False)}
    assert status["reapy bridge action"] is True  # the working entry isn't hidden by the stale one

    assert register_lua_action(resource, script) == '"_RScurrent"'
    assert str(stale) not in kb.read_text(encoding="utf-8")
    assert '"_RSstale"' == find_registered_action(resource, script)  # first entry for this path


def test_entry_for_another_existing_copy_is_left_alone(tmp_path):
    resource = tmp_path / "REAPER"
    resource.mkdir()
    script = tmp_path / "rt" / "activate_reapy_server.py"
    script.parent.mkdir()
    script.write_text("#", encoding="utf-8")
    other = tmp_path / "other" / "activate_reapy_server.py"
    other.parent.mkdir()
    other.write_text("#", encoding="utf-8")
    kb = resource / "reaper-kb.ini"
    kb.write_text(f'SCR 4 0 RSother "Custom: activate_reapy_server.py" "{other.resolve()}"\n', encoding="utf-8")

    action_id = register_lua_action(resource, script)

    assert action_id != '"_RSother"'
    assert str(other.resolve()) in kb.read_text(encoding="utf-8")


def test_check_setup_reports_configured_install(tmp_path):
    resource = tmp_path / "REAPER"
    resource.mkdir()
    (resource / "reaper.ini").write_text("[reaper]\ncsurf_cnt=0\n", encoding="utf-8")
    lib = tmp_path / "rt" / "lib" / "libpython3.12.dylib"
    lib.parent.mkdir(parents=True)
    lib.write_bytes(b"x")
    activate = tmp_path / "rt" / "activate_reapy_server.py"
    activate.write_text("#", encoding="utf-8")

    before = {i.label: i.ok for i in check_setup(resource, reaper_running=False, connected=False)}
    assert before["Name Regions action (tnm_trigger_region_tool)"] is False
    assert before["Breathing action (tnm_trigger_breathing_tool)"] is False

    configure_reaper(resource, PythonRuntime(lib, activate))
    after = {i.label: i.ok for i in check_setup(resource, reaper_running=False, connected=False)}
    assert after["Python enabled in Reaper"] is True
    assert after["reapy web interface"] is True
    assert after["reapy bridge action"] is True
    assert after["Name Regions action (tnm_trigger_region_tool)"] is True
    assert after["Breathing action (tnm_trigger_breathing_tool)"] is True
    assert after["Reaper running"] is None


# --- reapy bridge: local-only -------------------------------------------------

from tnm_vofx.reaper_setup import (
    bridge_is_local_only,
    make_bridge_local_only,
    make_bridge_port_dynamic,
)


def _runtime_with_real_reapy_server(tmp_path):
    """A runtime layout holding the real bridge files from the pinned reapy version."""
    reapy_dir = tmp_path / "reaper-python" / "lib" / "python3.12" / "site-packages" / "reapy"
    (reapy_dir / "tools" / "network").mkdir(parents=True)
    (reapy_dir / "reascripts").mkdir()
    server = reapy_dir / "tools" / "network" / "server.py"
    server.write_text(REAL_SERVER.read_text(encoding="utf-8"), encoding="utf-8")
    activate = reapy_dir / "reascripts" / "activate_reapy_server.py"
    activate.write_text(REAL_ACTIVATE.read_text(encoding="utf-8"), encoding="utf-8")
    return tmp_path / "reaper-python", server, activate


def test_real_reapy_bridge_is_patched_to_loopback(tmp_path):
    runtime_dir, server, activate = _runtime_with_real_reapy_server(tmp_path)
    assert bridge_is_local_only(activate) is False  # pinned reapy listens on every interface

    make_bridge_local_only(runtime_dir)
    text = server.read_text(encoding="utf-8")
    assert '("127.0.0.1", port)' in text and '"0.0.0.0"' not in text
    assert bridge_is_local_only(activate) is True

    make_bridge_local_only(runtime_dir)  # idempotent
    assert server.read_text(encoding="utf-8") == text
    compile(text, str(server), "exec")  # still valid Python


def test_patch_refuses_unrecognized_reapy(tmp_path):
    runtime_dir, server, _ = _runtime_with_real_reapy_server(tmp_path)
    server.write_text("def something_else(): pass\n", encoding="utf-8")
    with pytest.raises(ReaperSetupError):
        make_bridge_local_only(runtime_dir)


def test_check_setup_reports_exposed_bridge(tmp_path):
    runtime_dir, _, activate = _runtime_with_real_reapy_server(tmp_path)
    resource = tmp_path / "REAPER"
    resource.mkdir()
    (resource / "reaper.ini").write_text("[reaper]\ncsurf_cnt=0\n", encoding="utf-8")
    lib = runtime_dir / "lib" / "libpython3.12.dylib"
    lib.write_bytes(b"x")
    configure_reaper(resource, PythonRuntime(lib, activate))

    label = "reapy bridge only reachable from this computer"
    status = {i.label: i.ok for i in check_setup(resource, reaper_running=False, connected=False)}
    assert status[label] is False
    make_bridge_local_only(runtime_dir)
    status = {i.label: i.ok for i in check_setup(resource, reaper_running=False, connected=False)}
    assert status[label] is True


def test_real_reapy_bridge_port_is_patched_to_pick_a_free_port(tmp_path):
    import socket

    runtime_dir, _, activate = _runtime_with_real_reapy_server(tmp_path)
    make_bridge_port_dynamic(runtime_dir)
    text = activate.read_text(encoding="utf-8")
    assert "server_port = _tnm_vofx_free_port(reapy.config.REAPY_SERVER_PORT)" in text
    compile(text, str(activate), "exec")  # still valid Python
    make_bridge_port_dynamic(runtime_dir)  # idempotent
    assert activate.read_text(encoding="utf-8") == text

    # Run the injected helper on its own (the script itself only runs inside Reaper).
    helper_src = text[text.index("def _tnm_vofx_free_port") : text.index("def get_new_reapy_server")]
    namespace: dict = {}
    exec(compile(helper_src, "helper", "exec"), namespace)  # noqa: S102 -- our own injected helper
    pick = namespace["_tnm_vofx_free_port"]

    holder = socket.socket()
    holder.bind(("127.0.0.1", 0))
    holder.listen()
    taken = holder.getsockname()[1]
    try:
        assert pick(taken) not in (taken, 0)  # in use on this computer: picks another free port
    finally:
        holder.close()


def test_frozen_install_copies_every_action_and_the_shared_helper(tmp_path, monkeypatch):
    import tnm_vofx.reaper_setup as setup_module

    monkeypatch.setattr(setup_module, "IS_FROZEN", True)
    installed = setup_module._install_trigger_scripts(tmp_path)

    dest = tmp_path / "Scripts" / "tnm-vofx"
    assert set(installed) == {"Name Regions", "Breathing"}
    assert all(path.parent == dest and path.is_file() for path in installed.values())
    assert (dest / "tnm_trigger_common.lua").is_file()


def test_file_errors_name_the_file_and_say_what_to_do():
    from tnm_vofx.reaper_setup_flow import describe_file_error

    message = describe_file_error(PermissionError(13, "Permission denied", "/x/REAPER/reaper-kb.ini"))
    assert message.startswith("Permission denied: /x/REAPER/reaper-kb.ini\n")
    assert "Run Setup again" in message
    assert describe_file_error(OSError("disk full")) == "disk full"


def test_stale_entry_in_an_unreadable_home_folder_is_repointed(tmp_path, monkeypatch):
    # Another account's home folder on this Mac: looking inside raises
    # PermissionError instead of saying the file isn't there.
    import pathlib

    resource = tmp_path / "REAPER"
    resource.mkdir()
    (resource / "reaper.ini").write_text("[reaper]\ncsurf_cnt=0\n", encoding="utf-8")
    script = tmp_path / "rt" / "activate_reapy_server.py"
    script.parent.mkdir()
    script.write_text("#", encoding="utf-8")
    stale = tmp_path / "other-user" / "activate_reapy_server.py"
    kb = resource / "reaper-kb.ini"
    kb.write_text(f'SCR 4 0 RSstale "Custom: activate_reapy_server.py" "{stale}"\n', encoding="utf-8")

    real_is_file = pathlib.Path.is_file

    def is_file(self, *args, **kwargs):
        if "other-user" in str(self):
            raise PermissionError(13, "Permission denied", str(self))
        return real_is_file(self, *args, **kwargs)

    monkeypatch.setattr(pathlib.Path, "is_file", is_file)

    status = {i.label: i for i in check_setup(resource, reaper_running=False, connected=False)}
    assert status["reapy bridge action"].ok is False
    assert register_lua_action(resource, script) == '"_RSstale"'
    assert kb.read_text(encoding="utf-8").splitlines() == [
        f'SCR 4 0 RSstale "Custom: activate_reapy_server.py" {script.resolve()}'
    ]
