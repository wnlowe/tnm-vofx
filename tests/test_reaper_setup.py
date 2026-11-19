from tnm_vofx.reaper_setup import register_lua_action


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
    import pytest

    with pytest.raises(FileNotFoundError):
        register_lua_action(tmp_path, tmp_path / "does_not_exist.lua")
