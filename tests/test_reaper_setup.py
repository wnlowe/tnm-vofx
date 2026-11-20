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


def _make_runtime_tarball(path, payload=b"x"):
    files = {
        f"reaper-python/{_lib_name()}": payload,
        "reaper-python/lib/python3.12/site-packages/reapy/reascripts/activate_reapy_server.py": b"# reapy",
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


def test_install_bundled_runtime_reextracts_only_when_tarball_changes(tmp_path):
    dest = tmp_path / "appdata"
    runtime = install_bundled_runtime(_make_runtime_tarball(tmp_path / "a.tar.gz", b"v1"), dest)
    stray = runtime.shared_library.parent / "stray.txt"
    stray.write_text("left alone", encoding="utf-8")

    install_bundled_runtime(_make_runtime_tarball(tmp_path / "a.tar.gz", b"v1"), dest)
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
    extstate = (resource / "reaper-extstate.ini").read_text(encoding="utf-8")
    assert "activate_reapy_server" in extstate
    assert result.trigger_action_id.startswith('"_RS')

    # Re-running doesn't duplicate anything.
    configure_reaper(resource, PythonRuntime(lib, activate))
    kb_again = (resource / "reaper-kb.ini").read_text(encoding="utf-8")
    assert kb_again.count("SCR 4 0") == 2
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
    assert before["tnm_trigger_region_tool action"] is False

    configure_reaper(resource, PythonRuntime(lib, activate))
    after = {i.label: i.ok for i in check_setup(resource, reaper_running=False, connected=False)}
    assert after["Python enabled in Reaper"] is True
    assert after["reapy web interface"] is True
    assert after["reapy bridge action"] is True
    assert after["tnm_trigger_region_tool action"] is True
    assert after["Reaper running"] is None
