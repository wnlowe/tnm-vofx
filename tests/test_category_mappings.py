"""Category mappings: a marker name that means a differently named sheet category."""

import pytest

import tnm_vofx.region_tool.settings as settings_module
from tests.test_existing_regions import items_at, names
from tests.test_reaper_actions import FakeProject
from tnm_vofx.region_tool.reaper_actions import run_region_naming, suggest_from_marker
from tnm_vofx.region_tool.settings import (
    DEFAULT_CATEGORY_MAPPINGS,
    CategoryMapping,
    clean_category_mappings,
    load_category_mappings,
    mapping_for,
    marker_aliases,
    save_category_mappings,
)

GRAPPLE = CategoryMapping("Grapple Light", "Grapple Normal")
SHEET_CATEGORIES = ["Grapple Normal", "Grapple Heavy", "Taunt"]


@pytest.fixture
def app_data(tmp_path, monkeypatch):
    monkeypatch.setattr(settings_module, "app_data_dir", lambda: tmp_path)
    return tmp_path


def test_marker_name_suggests_the_sheet_category():
    assert suggest_from_marker("Grapple Light", SHEET_CATEGORIES, marker_aliases([GRAPPLE])) == "Grapple Normal"


def test_mapping_for():
    assert mapping_for("grapple normal", [GRAPPLE]) == GRAPPLE  # any capitalization
    assert mapping_for("Taunt", [GRAPPLE]) is None


def test_regions_are_always_named_from_the_sheet_category():
    # The marker only finds the sheet category; regions are named from the sheet category.
    result = run_region_naming(FakeProject(items_at(1, 2)), "Bob", "Grapple Normal", ["DLG_001"], existing_regions=[])
    assert names(result) == [
        "BOB/VOX/BOB_Grapple Normal/DLG_001",
        "BOB/VOX/BOB_Grapple Normal/MISSING_Bob_Grapple Normal_1",
    ]


def test_clean_category_mappings():
    raw = [
        {"marker": " Grapple Light ", "sheet": " Grapple Normal ", "folder_from": "sheet"},
        {"marker": "Other", "sheet": "grapple normal"},  # same sheet category: first kept
        {"marker": "", "sheet": "Taunt"},  # missing a name: dropped
        CategoryMapping(" Jump Small", "Jump Light "),
    ]
    assert clean_category_mappings(raw) == [  # an old saved "folder_from" is ignored
        CategoryMapping("Grapple Light", "Grapple Normal"),
        CategoryMapping("Jump Small", "Jump Light"),
    ]


def test_save_and_load(app_data):
    assert load_category_mappings() == list(DEFAULT_CATEGORY_MAPPINGS) == [GRAPPLE]  # nothing saved yet
    jump = CategoryMapping("Jump Small", "Jump Light")
    save_category_mappings([jump, CategoryMapping("", "")])
    assert load_category_mappings() == [jump]
    save_category_mappings([])  # a deliberately emptied list stays empty
    assert load_category_mappings() == []


def test_load_survives_a_broken_file(app_data):
    (app_data / settings_module.CATEGORY_MAPPINGS_FILENAME).write_text("{not json", encoding="utf-8")
    assert load_category_mappings() == list(DEFAULT_CATEGORY_MAPPINGS)


def test_settings_dialog_edits_the_mappings(app_data, qtbot, monkeypatch):
    import tnm_vofx.region_tool.gui.ingestion_dialog as dialog_module

    def no_reaper():
        raise dialog_module.ReaperUnavailableError("offline")

    monkeypatch.setattr(dialog_module, "current_project", no_reaper)
    monkeypatch.setattr(dialog_module, "load_global_settings", dialog_module.ProjectSettings)
    save_category_mappings([GRAPPLE])
    dialog = dialog_module.IngestionDialog()
    qtbot.addWidget(dialog)
    assert dialog.category_mappings() == [GRAPPLE]

    row = dialog._add_mapping_row(CategoryMapping("", ""))
    dialog.mappings_table.item(row, 0).setText("Jump Small")
    dialog.mappings_table.item(row, 1).setText("Jump Light")
    assert dialog.mappings_table.columnCount() == 2  # no "Folder from" choice any more
    assert dialog.category_mappings()[1] == CategoryMapping("Jump Small", "Jump Light")

    dialog.mappings_table.setCurrentCell(0, 0)
    dialog._remove_mapping()
    assert dialog.category_mappings() == [CategoryMapping("Jump Small", "Jump Light")]

    monkeypatch.setattr(dialog_module.QMessageBox, "warning", lambda *a, **kw: None)  # no spreadsheet picked
    dialog._on_save()  # machine-wide mappings are saved even without a spreadsheet
    assert load_category_mappings() == [CategoryMapping("Jump Small", "Jump Light")]
