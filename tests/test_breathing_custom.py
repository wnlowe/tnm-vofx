"""Categories, folders and health words added to a project (breathing_custom.py)."""

import pytest

from tests.test_breathing import items
from tests.test_reaper_actions import FakeProject
from tnm_vofx.region_tool import breathing as b
from tnm_vofx.region_tool.breathing import BreathingError, HealthWord
from tnm_vofx.region_tool.breathing_custom import (
    BreathingCustom,
    CustomCategory,
    load_breathing_custom,
    read_breathing_custom_from_rpp,
    region_renames,
    save_breathing_custom,
    suggested_kind,
)
from tnm_vofx.region_tool.settings import read_rpp_ext_state


def panting(health="Healthy", folder="PANTING", name=None, kind="panting"):
    return CustomCategory(b.BREATH, folder, name or f"{health} Panting", health, kind)


@pytest.fixture
def custom():
    custom = BreathingCustom()
    custom.add_folder("", "PANTING")
    return custom


def test_added_breath_category_names_regions_like_the_built_ins(custom):
    custom.add_category(panting("Weak"))
    category = b.find_category(b.BREATH, "weak panting", custom)
    assert category.custom
    assert b.breath_names(category, "Cross", [b.IN, b.OUT], []) == [
        "BREATHING/PANTING/Weak Panting/vox_breath_weak_panting_CROSS_in_01",
        "BREATHING/PANTING/Weak Panting/vox_breath_weak_panting_CROSS_out_01",
    ]
    assert "Weak Panting" in b.labels_for(b.BREATH, custom)
    assert "Weak Panting" not in b.labels_for(b.EFFORT, custom)
    assert "Weak Panting" not in b.labels_for(b.BREATH)  # built-ins only without the project's set


def test_added_category_can_go_in_a_built_in_folder_or_a_new_subfolder(custom):
    custom.add_category(CustomCategory(b.BREATH, "MEDIUM", "Healthy Panting", "Healthy", "panting"))
    climb = custom.add_folder("EFFORTS", "CLIMB")
    custom.add_category(CustomCategory(b.EFFORT, climb, "Injured Effort Climb", "Injured", "effort_climb"))
    category = b.find_category(b.EFFORT, "Injured Effort Climb", custom)
    assert b.breath_names(category, "cross", [b.IN], []) == [
        "BREATHING/EFFORTS/CLIMB/Injured Effort Climb/vox_breath_injured_effort_climb_CROSS_in_01"
    ]


@pytest.mark.parametrize(
    ("after_character", "expected"),
    [(False, "vox_breath_Normal_L2X_Inhale_CROSS_01A"), (True, "vox_breath_Normal_L2X_CROSS_in_01A")],
)
def test_added_transition_uses_the_chosen_code_and_pattern(after_character, expected):
    custom = BreathingCustom()
    custom.add_category(
        CustomCategory(b.TRANSITION, "TRANSITIONS", "Healthy Transition Light X", "Healthy", "L2X", after_character)
    )
    category = b.find_category(b.TRANSITION, "Healthy Transition Light X", custom)
    assert b.transition_names(category, "cross", b.IN, 1, 1, 1, []) == [
        f"BREATHING/TRANSITIONS/Healthy Transition Light X/{expected}"
    ]


def test_added_health_word_uses_its_own_words_per_mode():
    custom = BreathingCustom()
    custom.add_health_word(HealthWord("Exhausted", "exhausted", "Exhausted"))
    custom.add_category(CustomCategory(b.BREATH, "LIGHT", "Exhausted Light", "exhausted", "light"))
    custom.add_category(CustomCategory(b.TRANSITION, "TRANSITIONS", "Exhausted Transition Heavy Medium", "Exhausted", "H2M", False))
    light = b.find_category(b.BREATH, "Exhausted Light", custom)
    assert light.stem("cross", b.IN) == "vox_breath_exhausted_light_CROSS_in_"
    transition = b.find_category(b.TRANSITION, "Exhausted Transition Heavy Medium", custom)
    assert transition.stem("cross", b.OUT) == "vox_breath_Exhausted_H2M_Exhale_CROSS_"


@pytest.mark.parametrize(
    ("category", "message"),
    [
        (CustomCategory(b.BREATH, "LIGHT", "Healthy Light", "Healthy", "x"), "already has a category"),  # built-in path
        (CustomCategory(b.BREATH, "PANTING", "Healthy Medium", "Healthy", "x"), "already a Breath category"),  # label
        (CustomCategory(b.BREATH, "PANTING", "Healthy Jog", "Healthy", "x"), "already a Breath category"),  # old name
        (CustomCategory(b.BREATH, "NOPE", "Healthy Panting", "Healthy", "x"), "Pick a folder"),
        (CustomCategory(b.BREATH, "PANTING", "A/B", "Healthy", "x"), "can't contain"),
        (CustomCategory(b.BREATH, "PANTING", "Healthy Panting", "Tired", "x"), 'no health word "Tired"'),
        (CustomCategory(b.BREATH, "PANTING", "Healthy Panting", "Healthy", "two words"), "file-name word"),
        (CustomCategory(b.TRANSITION, "PANTING", "Healthy Panting", "Healthy", ""), "Transition code"),
    ],
)
def test_invalid_categories_are_refused(custom, category, message):
    with pytest.raises(BreathingError, match=message):
        custom.add_category(category)
    assert custom.categories == []


def test_same_name_is_fine_in_another_mode_but_not_twice_in_one(custom):
    custom.add_folder("EFFORTS", "CLIMB")
    custom.add_category(panting())
    custom.add_category(CustomCategory(b.EFFORT, "EFFORTS/CLIMB", "Healthy Panting", "Healthy", "effort_panting"))
    with pytest.raises(BreathingError):
        custom.add_category(panting(folder="MEDIUM"))


def test_adding_one_per_health_word_is_all_or_nothing(custom):
    custom.add_category(panting("Injured"))
    with pytest.raises(BreathingError):
        custom.add_categories([panting(h) for h in ("Healthy", "Weak", "Injured")])
    assert [c.name for c in custom.categories] == ["Injured Panting"]
    custom.add_categories([panting(h) for h in ("Healthy", "Weak")])
    assert len(custom.categories) == 3


def test_built_in_folders_and_core_health_words_are_locked(custom):
    for call in (
        lambda: custom.rename_folder("MEDIUM", "MID"),
        lambda: custom.remove_folder("EFFORTS"),
        lambda: custom.update_health_word("Weak", HealthWord("Feeble", "feeble", "feeble")),
        lambda: custom.remove_health_word("Healthy"),
    ):
        with pytest.raises(BreathingError):
            call()


def test_folders_need_unique_names_among_siblings(custom):
    with pytest.raises(BreathingError, match="already has"):
        custom.add_folder("", "panting")
    with pytest.raises(BreathingError, match="already has"):
        custom.add_folder("", "MEDIUM")
    custom.add_folder("MEDIUM", "PANTING")  # fine in another parent


def test_renaming_a_folder_moves_its_subfolders_and_categories(custom):
    custom.add_folder("PANTING", "SOFT")
    custom.add_category(panting(folder="PANTING/SOFT"))
    changes = custom.rename_folder("PANTING", "GASPING")
    assert custom.folders == ["GASPING", "GASPING/SOFT"]
    assert [(old.path, new.path) for old, new in changes] == [
        ("BREATHING/PANTING/SOFT/Healthy Panting", "BREATHING/GASPING/SOFT/Healthy Panting")
    ]


def test_removing_a_folder_removes_everything_in_it(custom):
    custom.add_folder("PANTING", "SOFT")
    custom.add_category(panting(folder="PANTING/SOFT"))
    custom.add_category(CustomCategory(b.BREATH, "MEDIUM", "Healthy Panting 2", "Healthy", "x"))
    removed = custom.remove_folder("PANTING")
    assert [c.name for c in removed] == ["Healthy Panting"]
    assert custom.folders == [] and [c.name for c in custom.categories] == ["Healthy Panting 2"]


def test_health_word_edits_follow_into_categories_and_removal_needs_it_unused(custom):
    custom.add_health_word(HealthWord("Tired", "tired", "Tired"))
    custom.add_category(panting("Tired", name="Tired Panting"))
    with pytest.raises(BreathingError, match="used by 1 category"):
        custom.remove_health_word("tired")
    changes = custom.update_health_word("Tired", HealthWord("Exhausted", "exhausted", "Exhausted"))
    assert custom.categories[0].health == "Exhausted"
    assert [(o.health_word, n.health_word) for o, n in changes] == [("tired", "exhausted")]
    with pytest.raises(BreathingError, match="already a health word"):
        custom.add_health_word(HealthWord("healthy", "a", "b"))


def test_suggested_file_word_drops_the_health_word():
    assert suggested_kind("Weak Panting", "Weak") == "panting"
    assert suggested_kind("Heavily Injured Deep Gasp!", "Heavily Injured") == "deep_gasp"
    assert suggested_kind("Panting", "Healthy") == "panting"


# --- renaming regions that already exist -------------------------------------


def test_region_renames_rebuild_folder_and_file_names(custom):
    old_category = custom.add_category(panting("Weak"))
    old = b.find_category(b.BREATH, "Weak Panting", custom)
    change = custom.update_category(old_category, panting("Weak", name="Weak Gasping", kind="gasping"))
    assert change[0] == old
    names = [
        "BREATHING/PANTING/Weak Panting/vox_breath_weak_panting_CROSS_in_03",
        "breathing/panting/weak panting/VOX_BREATH_WEAK_PANTING_cross_out_12",
        "BREATHING/PANTING/Weak Panting/something_else",
        "BREATHING/PANTING/Weak Panting 2/vox_breath_weak_panting_CROSS_in_01",
        "Mantle/HeavyExit/DLG_001",
    ]
    assert region_renames([change], names) == {
        names[0]: "BREATHING/PANTING/Weak Gasping/vox_breath_weak_gasping_CROSS_in_03",
        names[1]: "BREATHING/PANTING/Weak Gasping/vox_breath_weak_gasping_CROSS_out_12",
        names[2]: "BREATHING/PANTING/Weak Gasping/something_else",
    }


def test_region_renames_switch_transition_pattern():
    custom = BreathingCustom()
    old = custom.add_category(CustomCategory(b.TRANSITION, "TRANSITIONS", "Healthy L2X", "Healthy", "L2X", False))
    change = custom.update_category(old, CustomCategory(b.TRANSITION, "TRANSITIONS", "Healthy L2X", "Healthy", "L2X", True))
    name = "BREATHING/TRANSITIONS/Healthy L2X/vox_breath_Normal_L2X_Exhale_CROSS_02B"
    assert region_renames([change], [name]) == {name: "BREATHING/TRANSITIONS/Healthy L2X/vox_breath_Normal_L2X_CROSS_out_02B"}


def test_an_edit_that_keeps_names_needs_no_region_renames(custom):
    old = custom.add_category(panting())
    assert custom.update_category(old, panting()) is None


# --- saving in the project, importing from another .rpp -----------------------


class ExtStateProject(FakeProject):
    def __init__(self):
        super().__init__(items(0))
        self.state = {}
        self.dirty = False

    def get_ext_state(self, section, key):
        return self.state.get((section, key), "")

    def set_ext_state(self, section, key, value):
        self.state[(section, key)] = value

    def mark_dirty(self):
        self.dirty = True


def full_set():
    custom = BreathingCustom()
    custom.add_health_word(HealthWord("Kid's Tired", "kids_tired", "Kids_Tired"))
    custom.add_folder("", "PANTING")
    custom.add_folder("EFFORTS", "CLIMB")
    custom.add_category(panting("Kid's Tired", name="Kid`s Panting"))
    custom.add_category(CustomCategory(b.TRANSITION, "TRANSITIONS", "Weak L2X", "Weak", "L2X", True))
    return custom


def test_saved_in_the_project_and_loaded_back():
    project = ExtStateProject()
    assert load_breathing_custom(project) == BreathingCustom()
    custom = full_set()
    save_breathing_custom(project, custom)
    assert project.dirty
    assert "'" not in project.state[("tnm_vofx", "breathing_json")]
    assert load_breathing_custom(project) == custom


def test_damaged_saved_data_loads_what_it_can():
    assert BreathingCustom.from_json("{not json") == BreathingCustom()
    loaded = BreathingCustom.from_json(
        '{"folders":["A","NOPE/B"],"categories":[{"mode":"Breath","folder":"A","name":"Healthy X",'
        '"health":"Healthy","kind":"x"},{"mode":"Breath"}]}'
    )
    assert loaded.folders == ["A"] and [c.name for c in loaded.categories] == ["Healthy X"]


def rpp(value_line):
    return (
        "<REAPER_PROJECT 0.1 \"7.0/win64\" 1700000000\n"
        "  RIPPLE 0\n"
        "  <EXTSTATE\n"
        "    <OTHER\n"
        "      BREATHING_JSON nope\n"
        "    >\n"
        "    <TNM_VOFX\n"
        "      SETTINGS_JSON '{\"spreadsheet_path\": \"a b.xlsx\"}'\n"
        f"      {value_line}\n"
        "    >\n"
        "  >\n"
        "  <TRACK {X}\n"
        "    NAME \"BREATHING_JSON\"\n"
        "  >\n"
        ">\n"
    )


@pytest.mark.parametrize(
    ("line", "expected"),
    [("BREATHING_JSON '{\"a\": 1}'", '{"a": 1}'), ('BREATHING_JSON "x y"', "x y"), ("BREATHING_JSON `a\"'b`", "a\"'b"),
     ("BREATHING_JSON plain", "plain"), ("SOMETHING_ELSE 1", "")],
)
def test_reading_project_data_from_an_rpp_file(tmp_path, line, expected):
    path = tmp_path / "other.rpp"
    path.write_text(rpp(line), encoding="utf-8")
    assert read_rpp_ext_state(path, "tnm_vofx", "breathing_json") == expected
    assert read_rpp_ext_state(path, "tnm_vofx", "settings_json") == '{"spreadsheet_path": "a b.xlsx"}'


def test_import_from_another_rpp_adds_new_and_keeps_this_projects_versions(tmp_path):
    other = full_set()
    path = tmp_path / "other.rpp"
    path.write_text(rpp(f"BREATHING_JSON '{other.to_json()}'"), encoding="utf-8")
    imported = read_breathing_custom_from_rpp(path)
    assert imported == other

    here = BreathingCustom()
    here.add_health_word(HealthWord("Kid's Tired", "mine", "Mine"))
    here.add_folder("", "PANTING")
    report = here.merge(imported)
    assert here.health_word("kid's tired").breath_word == "mine"  # this project's version kept
    assert here.folders == ["PANTING", "EFFORTS/CLIMB"]
    assert [c.name for c in here.categories] == ["Kid`s Panting", "Weak L2X"]
    assert report.kept == ["Health word Kid's Tired"]
    assert "Folder EFFORTS/CLIMB" in report.added and "Folder PANTING" not in report.added


def test_run_breathing_works_with_an_added_category(custom):
    custom.add_category(panting())
    project = FakeProject(items(2))
    result = b.run_breathing(project, b.find_category(b.BREATH, "Healthy Panting", custom), "Cross", b.ALL_IN, existing_regions=[])
    assert [r.name.rpartition("/")[2] for r in result.regions] == [
        "vox_breath_default_panting_CROSS_in_01", "vox_breath_default_panting_CROSS_in_02",
    ]


# --- the editor (pop-ups stubbed) ---------------------------------------------


@pytest.fixture
def no_popups(monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(a[2]) or QMessageBox.StandardButton.Yes)
    for name in ("information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, name, lambda *a, **k: asked.append(a[2]))
    return asked


def select(dialog, kind, path):
    for item in dialog._all_items():
        data = item.data(0, 256)
        if data[0] == kind and data[1] == path:
            dialog.tree.setCurrentItem(item)
            return item
    raise AssertionError(path)


def test_editor_shows_built_ins_locked_and_adds_a_folder(qtbot, monkeypatch, no_popups):
    from PySide6.QtWidgets import QInputDialog

    from tnm_vofx.region_tool.gui.breathing_categories_dialog import (
        BreathingCategoriesDialog,
    )

    dialog = BreathingCategoriesDialog(ExtStateProject(), BreathingCustom(), [])
    qtbot.addWidget(dialog)
    select(dialog, "category", "BREATHING/MEDIUM/Healthy Jog")
    assert not dialog.edit_button.isEnabled() and not dialog.remove_button.isEnabled()
    assert dialog.add_category_button.isEnabled()  # adds to the category's folder

    select(dialog, "folder", "EFFORTS")
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("CLIMB", True))
    dialog._add_folder()
    assert dialog.custom.folders == ["EFFORTS/CLIMB"]
    assert dialog._selected() == ("folder", "EFFORTS/CLIMB")
    assert dialog.edit_button.isEnabled()


def test_category_editor_one_per_health_word_with_preview(qtbot):
    from PySide6.QtCore import Qt

    from tnm_vofx.region_tool.gui.breathing_categories_dialog import CategoryEditor

    custom = BreathingCustom()
    custom.add_folder("", "PANTING")
    custom.add_health_word(HealthWord("Exhausted", "exhausted", "Exhausted"))
    editor = CategoryEditor(custom, "PANTING")
    qtbot.addWidget(editor)
    editor.per_health_check.setChecked(True)
    qtbot.keyClicks(editor.name_edit, "Panting")
    assert editor.kind_edit.text() == "panting"
    editor.health_list.item(1).setCheckState(Qt.CheckState.Unchecked)  # Weak
    editor._on_ok()
    assert [c.name for c in editor.categories] == [
        "Healthy Panting", "Injured Panting", "Heavily Injured Panting", "Exhausted Panting",
    ]
    assert "BREATHING/PANTING/Healthy Panting/vox_breath_default_panting_CROSS_in_01" in editor.preview.text()


def test_editor_rename_offers_region_renames_and_save_writes_project(qtbot, monkeypatch, no_popups):
    from tnm_vofx.region_tool.gui import breathing_categories_dialog as module

    custom = BreathingCustom()
    custom.add_folder("", "PANTING")
    custom.add_category(panting())
    old_region = "BREATHING/PANTING/Healthy Panting/vox_breath_default_panting_CROSS_in_01"
    project = ExtStateProject()
    dialog = module.BreathingCategoriesDialog(project, custom, [old_region, "Other/DLG_1"])
    qtbot.addWidget(dialog)

    select(dialog, "folder", "PANTING")
    monkeypatch.setattr(module.QInputDialog, "getText", lambda *a, **k: ("GASPING", True))
    dialog._edit_selected()
    assert dialog.pending_region_renames() == {
        old_region: "BREATHING/GASPING/Healthy Panting/vox_breath_default_panting_CROSS_in_01"
    }
    assert custom.folders == ["PANTING"]  # the caller's copy is untouched until Save

    renamed = {}
    monkeypatch.setattr(module.reaper_actions, "rename_regions", lambda p, r: renamed.update(r) or len(r))
    dialog._save()
    assert renamed == {old_region: "BREATHING/GASPING/Healthy Panting/vox_breath_default_panting_CROSS_in_01"}
    assert load_breathing_custom(project).folders == ["GASPING"]
