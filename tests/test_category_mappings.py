"""Category mappings: a marker name that means a differently named sheet category."""

import pytest

import tnm_vofx.region_tool.settings as settings_module
from tests.test_existing_regions import items_at, names
from tests.test_reaper_actions import FakeProject
from tnm_vofx.region_tool.reaper_actions import run_region_naming, suggest_from_marker
from tnm_vofx.region_tool.settings import (
    DEFAULT_CATEGORY_MAPPINGS,
    FOLDER_FROM_MARKER,
    FOLDER_FROM_SHEET,
    CategoryMapping,
    clean_category_mappings,
    load_category_mappings,
    mapping_for,
    marker_aliases,
    naming_category,
    save_category_mappings,
)

GRAPPLE = CategoryMapping("Grapple Light", "Grapple Normal", FOLDER_FROM_MARKER)
SHEET_CATEGORIES = ["Grapple Normal", "Grapple Heavy", "Taunt"]


@pytest.fixture
def app_data(tmp_path, monkeypatch):
    monkeypatch.setattr(settings_module, "app_data_dir", lambda: tmp_path)
    return tmp_path


def test_marker_name_suggests_the_sheet_category():
    assert suggest_from_marker("Grapple Light", SHEET_CATEGORIES, marker_aliases([GRAPPLE])) == "Grapple Normal"


def test_naming_category_follows_folder_from():
    as_sheet = CategoryMapping("Grapple Light", "Grapple Normal", FOLDER_FROM_SHEET)
    assert naming_category("Grapple Normal", [GRAPPLE]) == "Grapple Light"
    assert naming_category("grapple normal", [GRAPPLE]) == "Grapple Light"  # any capitalization
    assert naming_category("Grapple Normal", [as_sheet]) == "Grapple Normal"
    assert naming_category("Taunt", [GRAPPLE]) == "Taunt"  # not mapped
    assert mapping_for("Taunt", [GRAPPLE]) is None


@pytest.mark.parametrize(
    "mapping, expected",
    [
        (GRAPPLE, ["Grapple/Light/DLG_001", "Grapple/Light/MISSING_Bob_Grapple Light_1"]),
        (
            CategoryMapping("Grapple Light", "Grapple Normal", FOLDER_FROM_SHEET),
            ["Grapple/Normal/DLG_001", "Grapple/Normal/MISSING_Bob_Grapple Normal_1"],
        ),
    ],
)
def test_regions_named_from_the_chosen_folder_source(mapping, expected):
    # The dialog looks up the DLG IDs under the sheet category, then names from naming_category.
    name = naming_category("Grapple Normal", [mapping])
    result = run_region_naming(FakeProject(items_at(1, 2)), "Bob", name, ["DLG_001"], existing_regions=[])
    assert names(result) == expected


def test_clean_category_mappings():
    raw = [
        {"marker": " Grapple Light ", "sheet": " Grapple Normal ", "folder_from": "sheet"},
        {"marker": "Other", "sheet": "grapple normal"},  # same sheet category: first kept
        {"marker": "", "sheet": "Taunt"},  # missing a name: dropped
        CategoryMapping("Jump Small", "Jump Light", "nonsense"),  # unknown source: marker
    ]
    assert clean_category_mappings(raw) == [
        CategoryMapping("Grapple Light", "Grapple Normal", FOLDER_FROM_SHEET),
        CategoryMapping("Jump Small", "Jump Light", FOLDER_FROM_MARKER),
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
    folder_combo = dialog.mappings_table.cellWidget(row, 2)
    assert folder_combo.currentData() == FOLDER_FROM_MARKER  # new rows default to the marker name
    folder_combo.setCurrentIndex(folder_combo.findData(FOLDER_FROM_SHEET))
    assert dialog.category_mappings()[1] == CategoryMapping("Jump Small", "Jump Light", FOLDER_FROM_SHEET)

    dialog.mappings_table.setCurrentCell(0, 0)
    dialog._remove_mapping()
    assert dialog.category_mappings() == [CategoryMapping("Jump Small", "Jump Light", FOLDER_FROM_SHEET)]

    monkeypatch.setattr(dialog_module.QMessageBox, "warning", lambda *a, **kw: None)  # no spreadsheet picked
    dialog._on_save()  # machine-wide lists are saved even without a spreadsheet
    assert load_category_mappings() == [CategoryMapping("Jump Small", "Jump Light", FOLDER_FROM_SHEET)]
