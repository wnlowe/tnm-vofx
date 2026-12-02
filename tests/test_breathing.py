"""Breathing region names (breath / effort / transition), checked against the delivery layout and reference rules."""

import pytest

from tests.test_reaper_actions import FakeItem, FakeProject
from tnm_vofx.region_tool import breathing as b
from tnm_vofx.region_tool.reaper_actions import ExistingRegion

GR = "MALE_01/Breathing/GR"


def cat(mode, name):
    category = b.find_category(mode, name)
    assert category is not None, name
    return category


def items(count):
    return [FakeItem(position=float(i), length=0.5, muted=False, track_index=0) for i in range(count)]


def test_there_are_32_categories_8_per_health_state():
    assert len(b.CATEGORIES) == 32
    assert len(b.categories_for(b.BREATH)) == 16
    assert len(b.categories_for(b.EFFORT)) == 8
    assert len(b.categories_for(b.TRANSITION)) == 8


def test_every_standard_folder_is_flat_under_gr_with_inhale_and_exhale():
    for category in b.CATEGORIES:
        assert category.folder == "GR"
        assert " " not in category.name
        assert category.region_folders("Male 01") == [
            f"{GR}/{category.name}/Inhale", f"{GR}/{category.name}/Exhale",
        ]  # fmt: skip
    health = ("Healthy", "Weak", "Injured", "Heavily_Injured")
    intensities = ("Extra_Light", "Light", "Medium", "Heavy", "Effort_Light", "Effort_Heavy",
                   "Transition_Heavy", "Transition_Light")  # fmt: skip
    assert {c.name for c in b.CATEGORIES} == {f"{h}_{i}" for h in health for i in intensities}


@pytest.mark.parametrize(
    ("mode", "category", "direction", "expected"),
    [
        # Breath: health word quirks kept ("default"), Heavily_Injured unified.
        (b.BREATH, "Healthy Extra Light", b.IN,
         f"{GR}/Healthy_Extra_Light/Inhale/vox_breath_default_xtra_light_MALE_01_in_01"),
        (b.BREATH, "Heavily Injured Extra Light", b.OUT,
         f"{GR}/Heavily_Injured_Extra_Light/Exhale/vox_breath_Heavily_Injured_xtra_light_MALE_01_out_01"),
        (b.BREATH, "Heavily Injured Light", b.IN,
         f"{GR}/Heavily_Injured_Light/Inhale/vox_breath_Heavily_Injured_light_MALE_01_in_01"),
        (b.BREATH, "Weak Medium", b.IN, f"{GR}/Weak_Medium/Inhale/vox_breath_weak_medium_MALE_01_in_01"),
        (b.BREATH, "Injured Heavy", b.OUT, f"{GR}/Injured_Heavy/Exhale/vox_breath_injured_heavy_MALE_01_out_01"),
        (b.EFFORT, "Healthy Effort Heavy", b.IN,
         f"{GR}/Healthy_Effort_Heavy/Inhale/vox_breath_default_effort_heavy_MALE_01_in_01"),
        # "Heavily Injured" efforts now have "Effort" in their folder like the others.
        (b.EFFORT, "Heavily Injured Effort Light", b.OUT,
         f"{GR}/Heavily_Injured_Effort_Light/Exhale/vox_breath_Heavily_Injured_effort_light_MALE_01_out_01"),
    ],
)  # fmt: skip
def test_breath_and_effort_names(mode, category, direction, expected):
    assert b.breath_names(cat(mode, category), "Male_01", [direction], []) == [expected]


@pytest.mark.parametrize(
    ("category", "direction", "expected"),
    [
        # Transition_Heavy is Heavy > Medium (H2M), Transition_Light is Medium > Light (M2L).
        ("Healthy Transition Heavy", b.IN,
         f"{GR}/Healthy_Transition_Heavy/Inhale/vox_breath_Normal_H2M_Inhale_MALE_01_01A"),
        ("Heavily Injured Transition Light", b.OUT,
         f"{GR}/Heavily_Injured_Transition_Light/Exhale/vox_breath_Heavily_Injured_M2L_Exhale_MALE_01_01A"),
        ("Injured Transition Heavy", b.IN,
         f"{GR}/Injured_Transition_Heavy/Inhale/vox_breath_Injured_H2M_Inhale_MALE_01_01A"),
        # Weak transitions put in/out after the character, as in the reference.
        ("Weak Transition Light", b.OUT, f"{GR}/Weak_Transition_Light/Exhale/vox_breath_weak_M2L_MALE_01_out_01A"),
    ],
)  # fmt: skip
def test_transition_names(category, direction, expected):
    assert b.transition_names(cat(b.TRANSITION, category), "male_01", direction, 1, 1, 1, []) == [expected]


def test_character_is_uppercase_with_underscores_in_folder_and_file_names():
    name = b.breath_names(cat(b.BREATH, "Healthy Light"), "Male 01", [b.IN], [])[0]
    assert name == f"{GR}/Healthy_Light/Inhale/vox_breath_default_light_MALE_01_in_01"


def test_same_intensity_in_two_modes_is_told_apart_by_mode():
    assert cat(b.BREATH, "Heavily Injured Light").name == "Heavily_Injured_Light"
    assert cat(b.EFFORT, "Heavily Injured Effort Light").name == "Heavily_Injured_Effort_Light"
    assert b.find_category(b.BREATH, "Healthy Effort Light") is None


def test_directions():
    assert b.directions(b.ALL_IN, 3) == ["in", "in", "in"]
    assert b.directions(b.ALL_OUT, 2) == ["out", "out"]
    assert b.directions(b.COMBO_IN_FIRST, 3) == ["in", "out", "in"]
    assert b.directions(b.COMBO_OUT_FIRST, 4) == ["out", "in", "out", "in"]


def test_combo_numbers_each_direction_on_its_own_in_its_own_folder():
    names = b.breath_names(cat(b.BREATH, "Healthy Medium"), "MALE_01", b.directions(b.COMBO_IN_FIRST, 3), [])
    assert [n.rpartition("/Healthy_Medium/")[2] for n in names] == [
        "Inhale/vox_breath_default_medium_MALE_01_in_01",
        "Exhale/vox_breath_default_medium_MALE_01_out_01",
        "Inhale/vox_breath_default_medium_MALE_01_in_02",
    ]


def test_numbers_continue_after_the_session_never_missing():
    category = cat(b.EFFORT, "Weak Effort Light")
    folder = f"{GR}/Weak_Effort_Light"
    existing = [
        f"{folder}/Inhale/vox_breath_weak_effort_light_MALE_01_in_01",
        f"{folder}/Inhale/vox_breath_weak_effort_light_MALE_01_in_14",
        f"{folder}/Exhale/vox_breath_weak_effort_light_MALE_01_out_03",
        f"{GR}/OTHER/Inhale/vox_breath_x_MALE_01_in_40",
    ]
    names = b.breath_names(category, "MALE_01", [b.IN, b.OUT, b.IN], existing)
    assert [n.rpartition("MALE_01_")[2] for n in names] == ["in_15", "out_04", "in_16"]


def test_other_characters_dont_affect_numbering():
    category = cat(b.BREATH, "Healthy Light")
    existing = ["FEMALE_01/Breathing/GR/Healthy_Light/Inhale/vox_breath_default_light_FEMALE_01_in_09"]
    assert b.breath_names(category, "MALE_01", [b.IN], existing)[0].endswith("MALE_01_in_01")


def test_numbers_past_99_keep_counting():
    category = cat(b.BREATH, "Healthy Light")
    existing = [f"{GR}/Healthy_Light/Inhale/vox_breath_default_light_MALE_01_in_99"]
    assert b.breath_names(category, "MALE_01", [b.IN], existing)[0].endswith("_in_100")


@pytest.mark.parametrize(
    ("count", "sets", "per_set", "expected"),
    [(12, 3, 4, [4, 4, 4]), (14, 3, 4, [4, 4, 6]), (9, 3, 4, [4, 4, 1]), (5, 1, 4, [5])],
)
def test_set_sizes_last_set_takes_the_rest(count, sets, per_set, expected):
    assert b.set_sizes(count, sets, per_set) == expected


def test_too_few_items_for_the_sets_is_an_error():
    with pytest.raises(b.BreathingError, match="at least 9"):
        b.set_sizes(7, 3, 4)


def test_transition_sets_get_letters_and_continue_after_the_session():
    category = cat(b.TRANSITION, "Healthy Transition Light")
    folder = f"{GR}/Healthy_Transition_Light"
    existing = [
        f"{folder}/Inhale/vox_breath_Normal_M2L_Inhale_MALE_01_01A",
        f"{folder}/Inhale/vox_breath_Normal_M2L_Inhale_MALE_01_02D",
        f"{folder}/Exhale/vox_breath_Normal_M2L_Exhale_MALE_01_07A",
    ]
    names = b.transition_names(category, "MALE_01", b.IN, 5, 2, 3, existing)
    assert [n.rpartition("_")[2] for n in names] == ["03A", "03B", "03C", "04A", "04B"]


def test_more_than_26_in_a_set_is_an_error():
    with pytest.raises(b.BreathingError):
        b.transition_names(cat(b.TRANSITION, "Weak Transition Heavy"), "MALE_01", b.IN, 27, 1, 1, [])


def test_run_creates_one_region_per_unmuted_item_in_timeline_order():
    selected = [*items(3), FakeItem(position=10.0, length=0.5, muted=True, track_index=0)]
    project = FakeProject(list(reversed(selected)))
    result = b.run_breathing(
        project, cat(b.BREATH, "Healthy Extra Light"), "Male 01", b.COMBO_OUT_FIRST, existing_regions=[]
    )
    assert result.selected == 3
    assert [(r.start, r.name.rpartition("/Healthy_Extra_Light/")[2]) for r in result.regions] == [
        (0.0, "Exhale/vox_breath_default_xtra_light_MALE_01_out_01"),
        (1.0, "Inhale/vox_breath_default_xtra_light_MALE_01_in_01"),
        (2.0, "Exhale/vox_breath_default_xtra_light_MALE_01_out_02"),
    ]
    assert all(r.name.startswith("MALE_01/Breathing/GR/") for r in result.regions)
    assert all(r.rendered_tracks == ["MASTER"] for r in result.regions)


def test_run_transitions_use_existing_regions_and_reject_combos():
    category = cat(b.TRANSITION, "Healthy Transition Heavy")
    existing = [
        ExistingRegion(50.0, 51.0, f"{GR}/Healthy_Transition_Heavy/Exhale/vox_breath_Normal_H2M_Exhale_MALE_01_02B")
    ]
    result = b.run_breathing(FakeProject(items(3)), category, "MALE_01", b.ALL_OUT, 1, 3, existing)
    assert [r.name.rpartition("_")[2] for r in result.regions] == ["03A", "03B", "03C"]

    with pytest.raises(b.BreathingError):
        b.run_breathing(FakeProject(items(2)), category, "MALE_01", b.COMBO_IN_FIRST, existing_regions=[])


def test_invalid_sets_create_nothing():
    project = FakeProject(items(7))
    with pytest.raises(b.BreathingError):
        b.run_breathing(project, cat(b.TRANSITION, "Weak Transition Heavy"), "MALE_01", b.ALL_IN, 3, 4, [])
    assert project.created_regions == []


def test_dialog_mode_switches_categories_directions_and_sets(qtbot):
    from tnm_vofx.region_tool.gui.breathing_dialog import BreathingDialog

    dialog = BreathingDialog(open_ingestion_dialog_callback=lambda: None)
    qtbot.addWidget(dialog)
    dialog._marker = "Healthy Effort Heavy"

    dialog.mode_combo.setCurrentText(b.EFFORT)
    assert dialog.category_field.value() == "Healthy Effort Heavy"
    assert dialog.direction_combo.count() == 4
    assert dialog.sets_row.isHidden()

    dialog._marker = "Weak Transition Light"
    dialog.mode_combo.setCurrentText(b.TRANSITION)
    assert dialog.category_field.value() == "Weak Transition Light"
    assert [dialog.direction_combo.itemText(i) for i in range(dialog.direction_combo.count())] == [
        "All Inhale", "All Exhale",
    ]
    assert not dialog.sets_row.isHidden()


def test_items_already_in_this_category_are_skipped_and_numbering_continues():
    category = cat(b.BREATH, "Healthy Light")
    project = FakeProject(items(3))
    first = b.run_breathing(project, category, "MALE_01", b.ALL_IN, existing_regions=[])
    assert len(first.regions) == 3

    existing = [ExistingRegion(r.start, r.end, r.name) for r in project.created_regions]
    project.selected_items = [*items(3), FakeItem(position=9.0, length=0.5, muted=False, track_index=0)]
    second = b.run_breathing(project, category, "MALE_01", b.ALL_IN, existing_regions=existing)
    assert second.already_named_items == 3
    assert [r.name.rpartition("MALE_01_")[2] for r in second.regions] == ["in_04"]


def test_items_already_named_in_either_direction_folder_are_skipped():
    category = cat(b.BREATH, "Healthy Light")
    project = FakeProject(items(2))
    b.run_breathing(project, category, "MALE_01", b.COMBO_IN_FIRST, existing_regions=[])
    existing = [ExistingRegion(r.start, r.end, r.name) for r in project.created_regions]
    second = b.run_breathing(project, category, "MALE_01", b.ALL_OUT, existing_regions=existing)
    assert second.already_named_items == 2 and second.regions == []


def test_a_region_for_another_character_doesnt_skip_the_item():
    existing = [ExistingRegion(0.0, 0.5, "FEMALE_01/Breathing/GR/Healthy_Light/Inhale/vox_breath_default_light_FEMALE_01_in_01")]
    result = b.run_breathing(FakeProject(items(1)), cat(b.BREATH, "Healthy Light"), "MALE_01", b.ALL_IN, 1, 1, existing)
    assert result.already_named_items == 0 and len(result.regions) == 1


def test_a_region_in_another_category_doesnt_skip_the_item():
    existing = [ExistingRegion(0.0, 0.5, f"{GR}/Weak_Light/Inhale/vox_breath_weak_light_MALE_01_in_01")]
    result = b.run_breathing(FakeProject(items(1)), cat(b.BREATH, "Healthy Light"), "MALE_01", b.ALL_IN, 1, 1, existing)
    assert result.already_named_items == 0 and len(result.regions) == 1


def test_sets_apply_to_the_items_left_after_skipping():
    category = cat(b.TRANSITION, "Healthy Transition Heavy")
    existing = [
        ExistingRegion(0.0, 0.5, f"{GR}/Healthy_Transition_Heavy/Inhale/vox_breath_Normal_H2M_Inhale_MALE_01_01A")
    ]
    result = b.run_breathing(FakeProject(items(5)), category, "MALE_01", b.ALL_IN, 2, 2, existing)
    assert result.already_named_items == 1
    assert [r.name.rpartition("_")[2] for r in result.regions] == ["02A", "02B", "03A", "03B"]


# --- Listed names, and the reference's old names still finding them ---------------


def test_lists_show_the_folder_names_with_spaces():
    assert b.labels_for(b.BREATH)[:4] == [
        "Healthy Extra Light", "Weak Extra Light", "Injured Extra Light", "Heavily Injured Extra Light",
    ]  # fmt: skip
    assert b.labels_for(b.EFFORT) == [c.name.replace("_", " ") for c in b.categories_for(b.EFFORT)]
    assert "Heavily Injured Effort Heavy" in b.labels_for(b.EFFORT)
    assert b.labels_for(b.TRANSITION)[:2] == ["Healthy Transition Heavy", "Weak Transition Heavy"]
    for mode in b.MODES:
        assert not any(word in label for label in b.labels_for(mode) for word in ("Idle", "Jog", "Sprint", "Medium Light"))


@pytest.mark.parametrize(
    ("mode", "old", "new"),
    [
        (b.BREATH, "Healthy Idle", "Healthy Extra Light"),
        (b.BREATH, "Injured Jog", "Injured Medium"),
        (b.BREATH, "Heavily Injured Sprint", "Heavily Injured Heavy"),
        (b.BREATH, "Healthy_Light", "Healthy Light"),  # the folder name
        (b.EFFORT, "Heavily Injured Heavy", "Heavily Injured Effort Heavy"),
        (b.TRANSITION, "Healthy Transition Heavy Medium", "Healthy Transition Heavy"),
        (b.TRANSITION, "Weak Transition Medium Light", "Weak Transition Light"),
        (b.TRANSITION, "Injured Transitions Heavy Medium", "Injured Transition Heavy"),
    ],
)
def test_old_names_find_the_new_categories(mode, old, new):
    assert cat(mode, old).label == new


def test_a_listed_name_wins_over_another_categorys_old_name():
    # "Heavily Injured Heavy" is a Breath label and the old name of an Effort: each mode finds its own.
    assert cat(b.BREATH, "Heavily Injured Heavy").name == "Heavily_Injured_Heavy"
    assert cat(b.EFFORT, "Heavily Injured Heavy").name == "Heavily_Injured_Effort_Heavy"


def test_old_names_find_the_new_ones_in_search_but_are_never_listed():
    from tnm_vofx.region_tool.fuzzy import best_matches

    labels, aliases = b.labels_for(b.BREATH), b.search_aliases(b.BREATH)
    assert best_matches("Healthy Jog", labels, aliases=aliases)[0] == "Healthy Medium"
    assert best_matches("weak sprint", labels, aliases=aliases)[0] == "Weak Heavy"
    assert best_matches("Injured Idle", labels, aliases=aliases)[0] == "Injured Extra Light"
    assert best_matches("Healthy Light", labels, aliases=aliases)[0] == "Healthy Light"
    for query in ("", "Healthy Jog", "jog"):
        assert set(best_matches(query, labels, aliases=aliases, limit=50)) <= set(labels)


def test_markers_with_old_names_pre_fill_the_new_ones():
    from tnm_vofx.region_tool.reaper_actions import suggest_from_marker

    labels, aliases = b.labels_for(b.BREATH), b.search_aliases(b.BREATH)
    assert suggest_from_marker("Healthy Jog", labels, aliases) == "Healthy Medium"
    assert suggest_from_marker("Heavily Injured Sprint", labels, aliases) == "Heavily Injured Heavy"
    assert suggest_from_marker("Weak Extra Light", labels, aliases) == "Weak Extra Light"
    labels, aliases = b.labels_for(b.TRANSITION), b.search_aliases(b.TRANSITION)
    assert suggest_from_marker("Healthy Transition Heavy Medium", labels, aliases) == "Healthy Transition Heavy"


def test_dialog_breath_mode_shows_new_names_and_old_marker_pre_fills(qtbot):
    from tnm_vofx.region_tool.gui.breathing_dialog import BreathingDialog

    dialog = BreathingDialog(open_ingestion_dialog_callback=lambda: None)
    qtbot.addWidget(dialog)
    dialog._marker = "Healthy Jog"
    dialog.mode_combo.setCurrentText(b.EFFORT)
    dialog.mode_combo.setCurrentText(b.BREATH)
    assert dialog.category_field.value() == "Healthy Medium"
    listed = [dialog.category_field.popup.item(i).text() for i in range(dialog.category_field.popup.count())]
    assert "Healthy Medium" in listed and not any("Jog" in item for item in listed)


# --- Pre-existing: files _01.._N made outside this session ----------------------

IN_FOLDER = f"{GR}/Healthy_Light/Inhale/vox_breath_default_light_MALE_01_in_"


def _tails(names):
    return [n.rpartition("MALE_01_")[2] for n in names]


def test_pre_existing_starts_numbering_after_it():
    names = b.breath_names(cat(b.BREATH, "Healthy Light"), "MALE_01", [b.IN, b.IN], [], pre_existing=5)
    assert _tails(names) == ["in_06", "in_07"]


def test_pre_existing_continues_after_session_regions_numbered_after_it():
    category = cat(b.BREATH, "Healthy Light")
    existing = [f"{IN_FOLDER}06", f"{IN_FOLDER}07", f"{IN_FOLDER}08"]
    assert _tails(b.breath_names(category, "MALE_01", [b.IN], existing, pre_existing=5)) == ["in_09"]
    assert b.overlapping_pre_existing(category, "MALE_01", [b.IN], existing, 5) == []


def test_session_numbers_inside_pre_existing_are_counted_after_it_and_reported():
    category = cat(b.BREATH, "Healthy Light")
    existing = [f"{IN_FOLDER}01", f"{IN_FOLDER}02", f"{IN_FOLDER}03"]
    assert _tails(b.breath_names(category, "MALE_01", [b.IN], existing, pre_existing=5)) == ["in_09"]
    assert b.overlapping_pre_existing(category, "MALE_01", [b.IN], existing, 5) == [
        "vox_breath_default_light_MALE_01_in_01",
        "vox_breath_default_light_MALE_01_in_02",
        "vox_breath_default_light_MALE_01_in_03",
    ]


def test_pre_existing_applies_to_each_direction_in_a_combo():
    category = cat(b.BREATH, "Healthy Light")
    existing = [f"{GR}/Healthy_Light/Exhale/vox_breath_default_light_MALE_01_out_06"]
    names = b.breath_names(category, "MALE_01", b.directions(b.COMBO_IN_FIRST, 4), existing, pre_existing=5)
    assert _tails(names) == ["in_06", "out_07", "in_07", "out_08"]


def test_run_breathing_ignores_pre_existing_for_transitions():
    category = cat(b.TRANSITION, "Healthy Transition Heavy")
    result = b.run_breathing(FakeProject(items(2)), category, "MALE_01", b.ALL_IN, 1, 2, [], pre_existing=5)
    assert [r.name.rpartition("_")[2] for r in result.regions] == ["01A", "01B"]
    assert result.overlapping_pre_existing == []


def test_run_breathing_reports_overlap():
    category = cat(b.EFFORT, "Weak Effort Light")
    existing = [
        ExistingRegion(50.0, 51.0, f"{GR}/Weak_Effort_Light/Inhale/vox_breath_weak_effort_light_MALE_01_in_02")
    ]
    result = b.run_breathing(
        FakeProject(items(1)), category, "MALE_01", b.ALL_IN, existing_regions=existing, pre_existing=3
    )
    assert _tails(result.names) == ["in_05"]
    assert result.overlapping_pre_existing == ["vox_breath_weak_effort_light_MALE_01_in_02"]


def test_dialog_hides_pre_existing_for_transitions_and_shows_saved_counts(qtbot):
    from tnm_vofx.region_tool.gui.breathing_dialog import BreathingDialog
    from tnm_vofx.region_tool.settings import PRE_EXISTING_BREATHING, pre_existing_key

    dialog = BreathingDialog(open_ingestion_dialog_callback=lambda: None)
    qtbot.addWidget(dialog)
    category = cat(b.BREATH, "Healthy Light")
    dialog._pre_existing = {pre_existing_key(PRE_EXISTING_BREATHING, "Male_01", category.key): 4}

    dialog.mode_combo.setCurrentText(b.BREATH)
    dialog.character_field.set_value("MALE_01")
    dialog.category_field.set_value(category.label)
    assert dialog.pre_existing_spin.value() == 4
    assert not dialog.pre_existing_row.isHidden()

    dialog.character_field.set_value("Someone Else")
    assert dialog.pre_existing_spin.value() == 0

    dialog.mode_combo.setCurrentText(b.TRANSITION)
    assert dialog.pre_existing_row.isHidden()
