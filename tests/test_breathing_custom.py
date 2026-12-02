"""Categories and health words added to a project (breathing_custom.py)."""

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

GR = "MALE_01/Breathing/GR"


def panting(health="Healthy", name=None, kind="panting", mode=b.BREATH):
    return CustomCategory(mode, name or f"{health} Panting", health, kind)


@pytest.fixture
def custom():
    return BreathingCustom()


def test_added_breath_category_gets_a_flat_folder_under_gr_like_the_built_ins(custom):
    custom.add_category(panting("Weak"))
    category = b.find_category(b.BREATH, "weak panting", custom)
    assert category.custom
    assert b.breath_names(category, "Male 01", [b.IN, b.OUT], []) == [
        f"{GR}/Weak_Panting/Inhale/vox_breath_weak_panting_MALE_01_in_01",
        f"{GR}/Weak_Panting/Exhale/vox_breath_weak_panting_MALE_01_out_01",
    ]
    assert b.find_category(b.BREATH, "Weak_Panting", custom) == category  # the folder name finds it too
    assert "Weak Panting" in b.labels_for(b.BREATH, custom)
    assert "Weak Panting" not in b.labels_for(b.EFFORT, custom)
    assert "Weak Panting" not in b.labels_for(b.BREATH)  # built-ins only without the project's set


@pytest.mark.parametrize(
    ("after_character", "expected"),
    [(False, "Inhale/vox_breath_Normal_L2X_Inhale_MALE_01_01A"), (True, "Inhale/vox_breath_Normal_L2X_MALE_01_in_01A")],
)
def test_added_transition_uses_the_chosen_code_and_pattern(after_character, expected):
    custom = BreathingCustom()
    custom.add_category(CustomCategory(b.TRANSITION, "Healthy Transition X", "Healthy", "L2X", after_character))
    category = b.find_category(b.TRANSITION, "Healthy Transition X", custom)
    assert b.transition_names(category, "male_01", b.IN, 1, 1, 1, []) == [f"{GR}/Healthy_Transition_X/{expected}"]


def test_added_health_word_uses_its_own_words_per_mode():
    custom = BreathingCustom()
    custom.add_health_word(HealthWord("Exhausted", "exhausted", "Exhausted"))
    custom.add_category(CustomCategory(b.BREATH, "Exhausted Light", "exhausted", "light"))
    custom.add_category(CustomCategory(b.TRANSITION, "Exhausted Transition Heavy", "Exhausted", "H2M", False))
    light = b.find_category(b.BREATH, "Exhausted Light", custom)
    assert light.stem("male_01", b.IN) == "vox_breath_exhausted_light_MALE_01_in_"
    transition = b.find_category(b.TRANSITION, "Exhausted Transition Heavy", custom)
    assert transition.stem("male_01", b.OUT) == "vox_breath_Exhausted_H2M_Exhale_MALE_01_"


@pytest.mark.parametrize(
    ("category", "message"),
    [
        (CustomCategory(b.BREATH, "Healthy Light", "Healthy", "x"), "already has a category folder"),  # built-in
        (CustomCategory(b.EFFORT, "Healthy_Light", "Healthy", "x"), "already has a category folder"),  # same folder
        (CustomCategory(b.BREATH, "A/B", "Healthy", "x"), "can't contain"),
        (CustomCategory(b.BREATH, "Healthy Panting", "Tired", "x"), 'no health word "Tired"'),
        (CustomCategory(b.BREATH, "Healthy Panting", "Healthy", "two words"), "file-name word"),
        (CustomCategory(b.TRANSITION, "Healthy Panting", "Healthy", ""), "Transition code"),
    ],
)
def test_invalid_categories_are_refused(custom, category, message):
    with pytest.raises(BreathingError, match=message):
        custom.add_category(category)
    assert custom.categories == []


def test_each_name_has_one_folder_whatever_the_mode(custom):
    custom.add_category(panting())
    with pytest.raises(BreathingError, match="already has a category folder"):
        custom.add_category(panting(kind="effort_panting", mode=b.EFFORT))
    with pytest.raises(BreathingError, match="already has a category folder"):
        custom.add_category(panting(name="Healthy  panting"))  # same folder, any capitalization and spacing


def test_adding_one_per_health_word_is_all_or_nothing(custom):
    custom.add_category(panting("Injured"))
    with pytest.raises(BreathingError):
        custom.add_categories([panting(h) for h in ("Healthy", "Weak", "Injured")])
    assert [c.name for c in custom.categories] == ["Injured Panting"]
    custom.add_categories([panting(h) for h in ("Healthy", "Weak")])
    assert len(custom.categories) == 3


def test_core_health_words_are_locked(custom):
    for call in (
        lambda: custom.update_health_word("Weak", HealthWord("Feeble", "feeble", "feeble")),
        lambda: custom.remove_health_word("Healthy"),
    ):
        with pytest.raises(BreathingError):
            call()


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
        f"{GR}/Weak_Panting/Inhale/vox_breath_weak_panting_MALE_01_in_03",
        "female_01/breathing/gr/weak_panting/exhale/VOX_BREATH_WEAK_PANTING_female_01_out_12",
        f"{GR}/Weak_Panting/something_else",
        f"{GR}/Weak_Panting_2/Inhale/vox_breath_weak_panting_MALE_01_in_01",
        "MALE_01/VOX/MALE_01_HeavyExit/DLG_001",
    ]
    assert region_renames([change], names) == {
        names[0]: f"{GR}/Weak_Gasping/Inhale/vox_breath_weak_gasping_MALE_01_in_03",
        names[1]: "female_01/Breathing/GR/Weak_Gasping/exhale/vox_breath_weak_gasping_FEMALE_01_out_12",
        names[2]: f"{GR}/Weak_Gasping/something_else",
    }


def test_region_renames_switch_transition_pattern():
    custom = BreathingCustom()
    old = custom.add_category(CustomCategory(b.TRANSITION, "Healthy L2X", "Healthy", "L2X", False))
    change = custom.update_category(old, CustomCategory(b.TRANSITION, "Healthy L2X", "Healthy", "L2X", True))
    name = f"{GR}/Healthy_L2X/Exhale/vox_breath_Normal_L2X_Exhale_MALE_01_02B"
    assert region_renames([change], [name]) == {name: f"{GR}/Healthy_L2X/Exhale/vox_breath_Normal_L2X_MALE_01_out_02B"}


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
    custom.add_category(panting("Kid's Tired", name="Kid`s Panting"))
    custom.add_category(CustomCategory(b.TRANSITION, "Weak L2X", "Weak", "L2X", True))
    return custom


def test_saved_in_the_project_and_loaded_back():
    project = ExtStateProject()
    assert load_breathing_custom(project) == BreathingCustom()
    custom = full_set()
    save_breathing_custom(project, custom)
    assert project.dirty
    assert "'" not in project.state[("tnm_vofx", "breathing_json")]
    assert load_breathing_custom(project) == custom


def test_damaged_or_older_saved_data_loads_what_it_can():
    assert BreathingCustom.from_json("{not json") == BreathingCustom()
    # Older projects saved folders and a folder per category: ignored, the categories still load.
    loaded = BreathingCustom.from_json(
        '{"folders":["A","NOPE/B"],"categories":[{"mode":"Breath","folder":"A","name":"Healthy X",'
        '"health":"Healthy","kind":"x"},{"mode":"Breath"}]}'
    )
    assert loaded == BreathingCustom(categories=[CustomCategory(b.BREATH, "Healthy X", "Healthy", "x")])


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
    here.add_category(CustomCategory(b.TRANSITION, "Weak L2X", "Weak", "L2X", False))
    report = here.merge(imported)
    assert here.health_word("kid's tired").breath_word == "mine"  # this project's version kept
    assert [c.name for c in here.categories] == ["Weak L2X", "Kid`s Panting"]
    assert here.categories[0].in_out_after_character is False  # this project's version kept
    assert report.kept == ["Health word Kid's Tired", "Category Weak L2X"]
    assert report.added == ["Category Kid`s Panting"]


def test_run_breathing_works_with_an_added_category(custom):
    custom.add_category(panting())
    project = FakeProject(items(2))
    result = b.run_breathing(project, b.find_category(b.BREATH, "Healthy Panting", custom), "MALE_01", b.ALL_IN, existing_regions=[])
    assert [r.name for r in result.regions] == [
        f"{GR}/Healthy_Panting/Inhale/vox_breath_default_panting_MALE_01_in_01",
        f"{GR}/Healthy_Panting/Inhale/vox_breath_default_panting_MALE_01_in_02",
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


def select(dialog, path):
    for item in dialog._all_items():
        data = item.data(0, 256)
        if data is not None and data[0] == path:
            dialog.tree.setCurrentItem(item)
            return item
    raise AssertionError(path)


def test_editor_lists_categories_flat_under_gr_with_built_ins_locked(qtbot, no_popups):
    from tnm_vofx.region_tool.gui.breathing_categories_dialog import (
        BreathingCategoriesDialog,
    )

    custom = BreathingCustom()
    custom.add_category(panting())
    dialog = BreathingCategoriesDialog(ExtStateProject(), custom, [])
    qtbot.addWidget(dialog)
    root = dialog.tree.topLevelItem(0)
    assert dialog.tree.topLevelItemCount() == 1 and root.text(0) == "Breathing/GR"
    assert root.childCount() == 33 and root.child(32).text(0) == "Healthy_Panting"

    select(dialog, "Breathing/GR/Healthy_Medium")
    assert not dialog.edit_button.isEnabled() and not dialog.remove_button.isEnabled()
    assert dialog.add_category_button.isEnabled()

    select(dialog, "Breathing/GR/Healthy_Panting")
    assert dialog.edit_button.isEnabled() and dialog.remove_button.isEnabled()
    dialog._remove_selected()
    assert dialog.custom.categories == [] and custom.categories == [panting()]  # the caller's copy is untouched


def test_category_editor_one_per_health_word_with_preview(qtbot):
    from PySide6.QtCore import Qt

    from tnm_vofx.region_tool.gui.breathing_categories_dialog import CategoryEditor

    custom = BreathingCustom()
    custom.add_health_word(HealthWord("Exhausted", "exhausted", "Exhausted"))
    editor = CategoryEditor(custom)
    qtbot.addWidget(editor)
    editor.per_health_check.setChecked(True)
    qtbot.keyClicks(editor.name_edit, "Panting")
    assert editor.kind_edit.text() == "panting"
    editor.health_list.item(1).setCheckState(Qt.CheckState.Unchecked)  # Weak
    editor._on_ok()
    assert [c.name for c in editor.categories] == [
        "Healthy Panting", "Injured Panting", "Heavily Injured Panting", "Exhausted Panting",
    ]
    assert f"{GR}/Healthy_Panting/Inhale/vox_breath_default_panting_MALE_01_in_01" in editor.preview.text()


def test_editor_rename_offers_region_renames_and_save_writes_project(qtbot, monkeypatch, no_popups):
    from tnm_vofx.region_tool.gui import breathing_categories_dialog as module

    custom = BreathingCustom()
    custom.add_category(panting())
    old_region = f"{GR}/Healthy_Panting/Inhale/vox_breath_default_panting_MALE_01_in_01"
    new_region = f"{GR}/Healthy_Gasping/Inhale/vox_breath_default_gasping_MALE_01_in_01"
    project = ExtStateProject()
    dialog = module.BreathingCategoriesDialog(project, custom, [old_region, "MALE_01/VOX/MALE_01_Taunt/DLG_1"])
    qtbot.addWidget(dialog)

    class Editor:
        def __init__(self, *args, **kwargs):
            self.categories = [panting(name="Healthy Gasping", kind="gasping")]

        def exec(self):
            return module.QDialog.DialogCode.Accepted

    monkeypatch.setattr(module, "CategoryEditor", Editor)
    select(dialog, "Breathing/GR/Healthy_Panting")
    dialog._edit_selected()
    assert dialog.pending_region_renames() == {old_region: new_region}
    assert dialog._selected()[0] == "Breathing/GR/Healthy_Gasping"
    assert custom.categories == [panting()]  # the caller's copy is untouched until Save

    renamed = {}
    monkeypatch.setattr(module.reaper_actions, "rename_regions", lambda p, r: renamed.update(r) or len(r))
    dialog._save()
    assert renamed == {old_region: new_region}
    assert load_breathing_custom(project).categories == [panting(name="Healthy Gasping", kind="gasping")]
