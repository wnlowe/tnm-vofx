"""Xeno breathing (Cross Xeno / Stealth Xeno, breaths and tics), checked against the XENO_BREATHING reference."""

import pytest

from tests.test_breathing import items
from tests.test_reaper_actions import FakeProject
from tnm_vofx.region_tool import breathing as b
from tnm_vofx.region_tool.reaper_actions import ExistingRegion

X = "XENO_BREATHING"


def cat(creature, mode, label):
    category = b.find_category(mode, label, creature=creature)
    assert category is not None, label
    return category


def test_each_type_has_its_own_modes():
    assert b.modes_for(b.STANDARD) == (b.BREATH, b.EFFORT, b.TRANSITION)
    assert b.modes_for(b.CROSS_XENO) == (b.BREATH, b.EFFORT, b.TIC)
    assert b.modes_for(b.STEALTH_XENO) == (b.BREATH, b.TIC)


def test_category_counts():
    assert len(b.categories_for(b.BREATH, creature=b.CROSS_XENO)) == 8  # 4 intensities x Healthy/Injured
    assert len(b.categories_for(b.EFFORT, creature=b.CROSS_XENO)) == 4
    assert len(b.categories_for(b.TIC, creature=b.CROSS_XENO)) == 9
    assert len(b.categories_for(b.BREATH, creature=b.STEALTH_XENO)) == 2
    assert len(b.categories_for(b.TIC, creature=b.STEALTH_XENO)) == 3


def test_standard_lists_are_unchanged():
    assert len(b.CATEGORIES) == 32
    assert not any(label in b.labels_for(b.BREATH) for label in b.labels_for(b.BREATH, creature=b.CROSS_XENO))
    assert b.find_category(b.BREATH, "Healthy Heavy (Sprint)") is None  # a xeno label isn't Standard
    assert b.find_category(b.BREATH, "Healthy Heavy", creature=b.CROSS_XENO) is None


@pytest.mark.parametrize(
    ("creature", "mode", "label", "character", "direction", "expected"),
    [
        (b.CROSS_XENO, b.BREATH, "Healthy Heavy (Sprint)", "XENO_CROSS", b.IN,
         f"{X}/CROSS_XENO/Breathing/Heavy(Sprint)/Healthy/Inhale/vox_breath_default_heavy_XENO_CROSS_in_001"),
        (b.CROSS_XENO, b.BREATH, "Injured Idle (Extra Light)", "xeno_cross", b.OUT,
         f"{X}/CROSS_XENO/Breathing/Idle/Injured/Exhale/vox_breath_injured_xtra_light_XENO_CROSS_out_001"),
        (b.CROSS_XENO, b.BREATH, "Healthy Medium (Jog)", "XENO_CROSS", b.OUT,
         f"{X}/CROSS_XENO/Breathing/Medium(Jog)/Healthy/Exhale/vox_breath_default_medium_XENO_CROSS_out_001"),
        (b.CROSS_XENO, b.BREATH, "Injured Light (Walk)", "XENO_CROSS", b.IN,
         f"{X}/CROSS_XENO/Breathing/Light(Walk)/Injured/Inhale/vox_breath_injured_light_XENO_CROSS_in_001"),
        (b.CROSS_XENO, b.EFFORT, "Healthy Effort Heavy (Crouch Full Speed Walk)", "XENO_CROSS", b.OUT,
         (f"{X}/CROSS_XENO/Breathing/Effort(Heavy) - Crouch Full Speed Walk/Healthy/Exhale/"
          "vox_breath_default_effort_heavy_XENO_CROSS_out_001")),
        (b.CROSS_XENO, b.EFFORT, "Injured Effort Light (Crouch Idle+Walk)", "XENO_CROSS", b.IN,
         (f"{X}/CROSS_XENO/Breathing/Effort(Light) -Crouch Idle+Walk/Injured/Inhale/"
          "vox_breath_injured_effort_light_XENO_CROSS_in_001")),
        (b.STEALTH_XENO, b.BREATH, "Idle (Extra Light)", "XENO_STEALTH_M_01", b.OUT,
         f"{X}/STEALTH_XENO/Breathing/Idle/Exhales/VOX_BRTH_XENO_STEALTH_M_01_XL_Exhale_01"),
        (b.STEALTH_XENO, b.BREATH, "Medium (Sprint)", "XENO_STEALTH_M_01", b.IN,
         f"{X}/STEALTH_XENO/Breathing/Medium(Sprint)/Inhales/VOX_BRTH_XENO_STEALTH_M_01_M_Inhale_01"),
    ],
)  # fmt: skip
def test_breath_names(creature, mode, label, character, direction, expected):
    assert b.breath_names(cat(creature, mode, label), character, [direction], []) == [expected]


@pytest.mark.parametrize(
    ("creature", "label", "character", "expected"),
    [
        (b.CROSS_XENO, "Idle Mumble Confused", "XENO_CROSS_01",
         f"{X}/CROSS_XENO/Breathing_TICS/Idle/VOX_XENO_CROSS_01_Mumble_Confused_01"),
        (b.CROSS_XENO, "Idle Tics Environment Calm", "XENO_CROSS_01",
         f"{X}/CROSS_XENO/Breathing_TICS/Idle/VOX_XENO_CROSS_01_Tics_Environment_Calm_01"),
        (b.CROSS_XENO, "Jog Mumble Stable", "XENO_CROSS_01",
         f"{X}/CROSS_XENO/Breathing_TICS/Jog/VOX_XENO_CROSS_01_Jog_Mumble_Mumble_Stable_01"),
        (b.CROSS_XENO, "Jog Mumble Story Confused", "XENO_CROSS_01",
         f"{X}/CROSS_XENO/Breathing_TICS/Jog/VOX_XENO_CROSS_01_Jog_Mumble_Story_Confused_01"),
        (b.STEALTH_XENO, "Weeping", "XENO_STEALTH_M_01",
         f"{X}/STEALTH_XENO/Breathing_TICs/Weeping (Plays when idle or Running)/VOX_XENO_STEALTH_M_01_Weeping_01"),
        (b.STEALTH_XENO, "Mumble Hate", "XENO_STEALTH_M_01",
         (f"{X}/STEALTH_XENO/Breathing_TICs/Mumble_Hate (Plays when idle or running)/"
          "VOX_XENO_STEALTH_M_01_Mumble_Hate_01")),
    ],
)  # fmt: skip
def test_tic_names(creature, label, character, expected):
    assert b.breath_names(cat(creature, b.TIC, label), character, [None], []) == [expected]


def test_cross_numbers_continue_per_direction_folder():
    category = cat(b.CROSS_XENO, b.BREATH, "Healthy Heavy (Sprint)")
    existing = [
        f"{category.path}/Inhale/vox_breath_default_heavy_XENO_CROSS_in_009",
        f"{category.path}/Exhale/vox_breath_default_heavy_XENO_CROSS_out_002",
    ]
    names = b.breath_names(category, "XENO_CROSS", b.directions(b.COMBO_IN_FIRST, 3), existing)
    assert [n.rpartition("/Breathing/")[2] for n in names] == [
        "Heavy(Sprint)/Healthy/Inhale/vox_breath_default_heavy_XENO_CROSS_in_010",
        "Heavy(Sprint)/Healthy/Exhale/vox_breath_default_heavy_XENO_CROSS_out_003",
        "Heavy(Sprint)/Healthy/Inhale/vox_breath_default_heavy_XENO_CROSS_in_011",
    ]


def test_tic_types_in_one_folder_number_separately():
    confused = cat(b.CROSS_XENO, b.TIC, "Idle Mumble Confused")
    stable = cat(b.CROSS_XENO, b.TIC, "Idle Mumble Stable")
    assert confused.path == stable.path and confused.key != stable.key  # separate Pre-existing counts
    existing = [f"{confused.path}/VOX_XENO_CROSS_01_Mumble_Confused_04"]
    assert b.breath_names(stable, "XENO_CROSS_01", [None], existing)[0].endswith("Mumble_Stable_01")
    names = b.breath_names(confused, "XENO_CROSS_01", [None, None], existing, pre_existing=6)
    assert [n.rpartition("_")[2] for n in names] == ["08", "09"]  # after 6 outside files + the session's one


def test_run_tics_ignores_direction_and_reports_overlap():
    category = cat(b.STEALTH_XENO, b.TIC, "Mumble Fear")
    existing = [ExistingRegion(50.0, 51.0, f"{category.path}/VOX_XENO_STEALTH_M_01_Mumble_Fear_02")]
    result = b.run_breathing(
        FakeProject(items(2)), category, "XENO_STEALTH_M_01", b.COMBO_IN_FIRST,
        existing_regions=existing, pre_existing=3,
    )  # fmt: skip
    assert [n.rpartition("_")[2] for n in result.names] == ["05", "06"]
    assert result.overlapping_pre_existing == ["VOX_XENO_STEALTH_M_01_Mumble_Fear_02"]


def test_items_already_named_in_either_direction_folder_are_skipped():
    category = cat(b.STEALTH_XENO, b.BREATH, "Idle (Extra Light)")
    project = FakeProject(items(2))
    first = b.run_breathing(project, category, "XENO_STEALTH_M_01", b.COMBO_OUT_FIRST, existing_regions=[])
    assert [r.name.rpartition("/Idle/")[2] for r in first.regions] == [
        "Exhales/VOX_BRTH_XENO_STEALTH_M_01_XL_Exhale_01",
        "Inhales/VOX_BRTH_XENO_STEALTH_M_01_XL_Inhale_01",
    ]
    existing = [ExistingRegion(r.start, r.end, r.name) for r in project.created_regions]
    second = b.run_breathing(project, category, "XENO_STEALTH_M_01", b.ALL_IN, existing_regions=existing)
    assert second.already_named_items == 2 and second.regions == []


def test_dialog_type_switches_modes_and_tics_hide_direction(qtbot):
    from tnm_vofx.region_tool.gui.breathing_dialog import BreathingDialog

    dialog = BreathingDialog(open_ingestion_dialog_callback=lambda: None)
    qtbot.addWidget(dialog)
    def modes():
        return [dialog.mode_combo.itemText(i) for i in range(dialog.mode_combo.count())]

    dialog.mode_combo.setCurrentText(b.EFFORT)
    dialog.type_combo.setCurrentText(b.CROSS_XENO)
    assert modes() == [b.BREATH, b.EFFORT, b.TIC]
    assert dialog.mode_combo.currentText() == b.EFFORT  # kept: Cross Xeno has it too

    dialog._marker = "Weeping"
    dialog.type_combo.setCurrentText(b.STEALTH_XENO)
    assert modes() == [b.BREATH, b.TIC]
    dialog.mode_combo.setCurrentText(b.TIC)
    assert dialog.category_field.value() == "Weeping"
    assert not dialog._form.isRowVisible(dialog.direction_combo)
    assert not dialog.pre_existing_row.isHidden()

    dialog.type_combo.setCurrentText(b.STANDARD)
    assert modes() == list(b.MODES)
    assert dialog._form.isRowVisible(dialog.direction_combo)
