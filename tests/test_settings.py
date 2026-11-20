from tnm_vofx.region_tool import settings as settings_module
from tnm_vofx.region_tool.settings import (
    ProjectSettings,
    load_global_settings,
    save_global_settings,
)


def test_load_global_settings_missing_file_returns_defaults(tmp_path, monkeypatch):
    monkeypatch.setattr(settings_module, "app_data_dir", lambda: tmp_path)
    assert load_global_settings() == ProjectSettings()


def test_save_then_load_global_settings_round_trips(tmp_path, monkeypatch):
    monkeypatch.setattr(settings_module, "app_data_dir", lambda: tmp_path)

    saved = ProjectSettings(
        spreadsheet_path="C:/sheets/vo.xlsx",
        sheet_name="Session 2",
        character_col="Char",
        category_col="Cat",
        dlgid_col="ID",
        last_character="Hero",
    )
    save_global_settings(saved)
    loaded = load_global_settings()

    assert loaded.spreadsheet_path == "C:/sheets/vo.xlsx"
    assert loaded.sheet_name == "Session 2"
    assert loaded.character_col == "Char"
    assert loaded.category_col == "Cat"
    assert loaded.dlgid_col == "ID"


def test_last_character_excluded_from_global_settings(tmp_path, monkeypatch):
    monkeypatch.setattr(settings_module, "app_data_dir", lambda: tmp_path)

    save_global_settings(ProjectSettings(spreadsheet_path="x.csv", last_character="Hero"))
    loaded = load_global_settings()

    assert loaded.last_character == ""


def test_settings_saved_before_sheets_existed_still_load(tmp_path, monkeypatch):
    import json

    monkeypatch.setattr(settings_module, "app_data_dir", lambda: tmp_path)
    old = {"spreadsheet_path": "vo.xlsx", "character_col": "C", "category_col": "K", "dlgid_col": "I"}
    (tmp_path / settings_module.GLOBAL_SETTINGS_FILENAME).write_text(json.dumps(old), encoding="utf-8")
    loaded = load_global_settings()
    assert loaded.sheet_name == ""  # = first sheet
    assert loaded.is_configured()
