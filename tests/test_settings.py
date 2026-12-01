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


class _ExtStateProject:
    def __init__(self):
        self.state = {}

    def get_ext_state(self, section, key):
        return self.state.get((section, key), "")

    def set_ext_state(self, section, key, value):
        self.state[(section, key)] = value


def test_pre_existing_counts_round_trip_per_key_and_zero_is_forgotten():
    from tnm_vofx.region_tool.settings import (
        PRE_EXISTING_REGIONS,
        load_pre_existing,
        pre_existing_key,
        remember_pre_existing,
    )

    project = _ExtStateProject()
    assert load_pre_existing(project) == {}
    key = pre_existing_key(PRE_EXISTING_REGIONS, " Bob ", "Taunt")
    assert key == pre_existing_key(PRE_EXISTING_REGIONS, "bob", "TAUNT")

    counts = load_pre_existing(project)
    remember_pre_existing(project, counts, key, 3)
    assert load_pre_existing(project) == {key: 3}
    remember_pre_existing(project, counts, key, 0)
    assert load_pre_existing(project) == {}


def test_bad_pre_existing_data_loads_as_empty():
    from tnm_vofx.region_tool.settings import (
        EXT_STATE_SECTION,
        PRE_EXISTING_KEY,
        load_pre_existing,
    )

    project = _ExtStateProject()
    project.state[(EXT_STATE_SECTION, PRE_EXISTING_KEY)] = "not json"
    assert load_pre_existing(project) == {}
