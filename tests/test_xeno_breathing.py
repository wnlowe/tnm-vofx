"""Xeno breathing (Xeno / Stealth Xeno / Guardian, breaths and tics) in the delivery layout."""

import pytest

from tests.test_breathing import items
from tests.test_reaper_actions import FakeProject
from tnm_vofx.region_tool import breathing as b
from tnm_vofx.region_tool.reaper_actions import ExistingRegion

X = "MALE_01/Breathing/Xeno"
S = "MALE_01/Breathing/Stealth Xeno"


def cat(creature, mode, label):
    category = b.find_category(mode, label, creature=creature)
    assert category is not None, label
    return category


def test_each_type_has_its_own_modes():
    assert b.CREATURES == ("Standard", "Xeno", "Stealth Xeno", "Guardian")
    assert b.modes_for(b.STANDARD) == (b.BREATH, b.EFFORT, b.TRANSITION)
    assert b.modes_for(b.XENO) == (b.BREATH, b.EFFORT, b.TIC)
    assert b.modes_for(b.STEALTH_XENO) == (b.BREATH, b.TIC)
    assert b.modes_for(b.GUARDIAN) == (b.BREATH,)


def test_category_counts():
    assert len(b.categories_for(b.BREATH, creature=b.XENO)) == 8  # 4 intensities x Healthy/Injured
    assert len(b.categories_for(b.EFFORT, creature=b.XENO)) == 4
    assert len(b.categories_for(b.TIC, creature=b.XENO)) == 3
    assert len(b.categories_for(b.BREATH, creature=b.STEALTH_XENO)) == 3
    assert b.labels_for(b.BREATH, creature=b.GUARDIAN) == ["Guardian"]
    assert len(b.categories_for(b.TIC, creature=b.STEALTH_XENO)) == 3


def test_standard_lists_are_separate():
    assert len(b.CATEGORIES) == 32
    assert not any(label in b.labels_for(b.BREATH) for label in b.labels_for(b.BREATH, creature=b.XENO))
    assert b.find_category(b.BREATH, "Healthy Heavy (Sprint)") is None  # a xeno label isn't Standard
    assert b.find_category(b.BREATH, "Healthy Heavy", creature=b.XENO) is None
    assert b.find_category(b.BREATH, "Heavy", creature=b.XENO) is None  # shared xeno folder names don't find one


@pytest.mark.parametrize(
    ("creature", "mode", "label", "direction", "expected"),
    [
        (b.XENO, b.BREATH, "Healthy Heavy (Sprint)", b.IN,
         f"{X}/Healthy/Heavy/Inhale/vox_breath_default_heavy_MALE_01_in_001"),
        (b.XENO, b.BREATH, "Injured Idle (Extra Light)", b.OUT,
         f"{X}/Injured/Extra_Light/Exhale/vox_breath_injured_xtra_light_MALE_01_out_001"),
        (b.XENO, b.BREATH, "Healthy Medium (Jog)", b.OUT,
         f"{X}/Healthy/Medium/Exhale/vox_breath_default_medium_MALE_01_out_001"),
        (b.XENO, b.BREATH, "Injured Light (Walk)", b.IN,
         f"{X}/Injured/Light/Inhale/vox_breath_injured_light_MALE_01_in_001"),
        (b.XENO, b.EFFORT, "Healthy Effort Heavy (Crouch Full Speed Walk)", b.OUT,
         f"{X}/Healthy/Effort_Heavy/Exhale/vox_breath_default_effort_heavy_MALE_01_out_001"),
        (b.XENO, b.EFFORT, "Injured Effort Light (Crouch Idle+Walk)", b.IN,
         f"{X}/Injured/Effort_Light/Inhale/vox_breath_injured_effort_light_MALE_01_in_001"),
        (b.STEALTH_XENO, b.BREATH, "Idle (Extra Light)", b.OUT,
         f"{S}/Breathing_Idle/Exhale/VOX_BRTH_XENO_STEALTH_M_01_XL_Exhale_01"),
        (b.STEALTH_XENO, b.BREATH, "Running", b.IN,
         f"{S}/Breathing_Running/Inhale/VOX_BRTH_XENO_STEALTH_M_01_M_Inhale_01"),
        (b.STEALTH_XENO, b.BREATH, "Attack", b.OUT,
         f"{S}/Breathing_Attack/Exhale/VOX_BRTH_XENO_STEALTH_M_01_H_Exhale_01"),
    ],
)  # fmt: skip
def test_breath_names(creature, mode, label, direction, expected):
    assert b.breath_names(cat(creature, mode, label), "male_01", [direction], []) == [expected]


@pytest.mark.parametrize(
    ("creature", "label", "expected"),
    [
        (b.XENO, "Mumble Fear", f"{X}/TICS/Mumble_Fear (Plays when idle or running)/VOX_MALE_01_Mumble_Fear_01"),
        (b.XENO, "Mumble Hate", f"{X}/TICS/Mumble_Hate (Plays when idle or running)/VOX_MALE_01_Mumble_Hate_01"),
        (b.XENO, "Weeping", f"{X}/TICS/Weeping (Plays when idle or running)/VOX_MALE_01_Weeping_01"),
        (b.STEALTH_XENO, "Weeping", f"{S}/TICS/Weeping (Plays when idle or running)/VOX_MALE_01_Weeping_01"),
        (b.STEALTH_XENO, "Mumble Hate",
         f"{S}/TICS/Mumble_Hate (Plays when idle or running)/VOX_MALE_01_Mumble_Hate_01"),
    ],
)  # fmt: skip
def test_tic_names_have_no_inhale_or_exhale_folder(creature, label, expected):
    assert b.breath_names(cat(creature, b.TIC, label), "MALE_01", [None], []) == [expected]


@pytest.mark.parametrize(
    ("character", "expected"),
    [
        ("MALE_01", "M_01"),
        ("FEMALE_02", "F_02"),
        ("STEALTH_XENO_FEMALE_04", "F_04"),
        ("ENEMY_MALE_03", "M_03"),
        ("LAYLA", "LAYLA"),
    ],
)
def test_gender_code(character, expected):
    assert b.gender_code(character) == expected


def test_guardian_names():
    category = cat(b.GUARDIAN, b.BREATH, "Guardian")
    folder = "ENEMY_MALE_01/Breathing/Guardian"
    assert b.breath_names(category, "ENEMY_MALE_01", b.directions(b.COMBO_OUT_FIRST, 3), []) == [
        f"{folder}/Exhale/vox_breath_xeno_guardian_ENEMY_MALE_01_out_001",
        f"{folder}/Inhale/vox_breath_xeno_guardian_ENEMY_MALE_01_in_001",
        f"{folder}/Exhale/vox_breath_xeno_guardian_ENEMY_MALE_01_out_002",
    ]


def test_xeno_numbers_continue_per_direction_folder():
    category = cat(b.XENO, b.BREATH, "Healthy Heavy (Sprint)")
    existing = [
        f"{X}/Healthy/Heavy/Inhale/vox_breath_default_heavy_MALE_01_in_009",
        f"{X}/Healthy/Heavy/Exhale/vox_breath_default_heavy_MALE_01_out_002",
    ]
    names = b.breath_names(category, "MALE_01", b.directions(b.COMBO_IN_FIRST, 3), existing)
    assert [n.rpartition("/Xeno/")[2] for n in names] == [
        "Healthy/Heavy/Inhale/vox_breath_default_heavy_MALE_01_in_010",
        "Healthy/Heavy/Exhale/vox_breath_default_heavy_MALE_01_out_003",
        "Healthy/Heavy/Inhale/vox_breath_default_heavy_MALE_01_in_011",
    ]


def test_tic_types_number_separately():
    fear = cat(b.XENO, b.TIC, "Mumble Fear")
    hate = cat(b.XENO, b.TIC, "Mumble Hate")
    assert fear.key != hate.key  # separate Pre-existing counts
    assert fear.key != cat(b.STEALTH_XENO, b.TIC, "Mumble Fear").key
    existing = [f"{X}/TICS/Mumble_Fear (Plays when idle or running)/VOX_MALE_01_Mumble_Fear_04"]
    assert b.breath_names(hate, "MALE_01", [None], existing)[0].endswith("Mumble_Hate_01")
    names = b.breath_names(fear, "MALE_01", [None, None], existing, pre_existing=6)
    assert [n.rpartition("_")[2] for n in names] == ["08", "09"]  # after 6 outside files + the session's one


def test_run_tics_ignores_direction_and_reports_overlap():
    category = cat(b.STEALTH_XENO, b.TIC, "Mumble Fear")
    existing = [
        ExistingRegion(50.0, 51.0, f"{S}/TICS/Mumble_Fear (Plays when idle or running)/VOX_MALE_01_Mumble_Fear_02")
    ]
    result = b.run_breathing(
        FakeProject(items(2)), category, "MALE_01", b.COMBO_IN_FIRST, existing_regions=existing, pre_existing=3,
    )  # fmt: skip
    assert [n.rpartition("_")[2] for n in result.names] == ["05", "06"]
    assert result.overlapping_pre_existing == ["VOX_MALE_01_Mumble_Fear_02"]


def test_items_already_named_in_either_direction_folder_are_skipped():
    category = cat(b.STEALTH_XENO, b.BREATH, "Idle (Extra Light)")
    project = FakeProject(items(2))
    first = b.run_breathing(project, category, "MALE_01", b.COMBO_OUT_FIRST, existing_regions=[])
    assert [r.name.rpartition("/Breathing_Idle/")[2] for r in first.regions] == [
        "Exhale/VOX_BRTH_XENO_STEALTH_M_01_XL_Exhale_01",
        "Inhale/VOX_BRTH_XENO_STEALTH_M_01_XL_Inhale_01",
    ]
    existing = [ExistingRegion(r.start, r.end, r.name) for r in project.created_regions]
    second = b.run_breathing(project, category, "MALE_01", b.ALL_IN, existing_regions=existing)
    assert second.already_named_items == 2 and second.regions == []


def test_dialog_type_switches_modes_and_tics_hide_direction(qtbot):
    from tnm_vofx.region_tool.gui.breathing_dialog import BreathingDialog

    dialog = BreathingDialog(open_ingestion_dialog_callback=lambda: None)
    qtbot.addWidget(dialog)
    def modes():
        return [dialog.mode_combo.itemText(i) for i in range(dialog.mode_combo.count())]

    assert [dialog.type_combo.itemText(i) for i in range(dialog.type_combo.count())] == list(b.CREATURES)
    dialog.mode_combo.setCurrentText(b.EFFORT)
    dialog.type_combo.setCurrentText(b.XENO)
    assert modes() == [b.BREATH, b.EFFORT, b.TIC]
    assert dialog.mode_combo.currentText() == b.EFFORT  # kept: Xeno has it too

    dialog._marker = "Weeping"
    dialog.type_combo.setCurrentText(b.STEALTH_XENO)
    assert modes() == [b.BREATH, b.TIC]
    dialog.mode_combo.setCurrentText(b.TIC)
    assert dialog.category_field.value() == "Weeping"
    assert not dialog._form.isRowVisible(dialog.direction_combo)
    assert not dialog.pre_existing_row.isHidden()

    dialog.type_combo.setCurrentText(b.GUARDIAN)
    assert modes() == [b.BREATH]
    assert dialog.category_field.value() == "Guardian"

    dialog.type_combo.setCurrentText(b.STANDARD)
    assert modes() == list(b.MODES)
    assert dialog._form.isRowVisible(dialog.direction_combo)
