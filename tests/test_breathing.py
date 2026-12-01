"""Breathing region names (breath / effort / transition), checked against the reference set's rules."""

import pytest

from tests.test_reaper_actions import FakeItem, FakeProject
from tnm_vofx.region_tool import breathing as b
from tnm_vofx.region_tool.reaper_actions import ExistingRegion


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


@pytest.mark.parametrize(
    ("mode", "category", "direction", "expected"),
    [
        # Breath: health word quirks kept ("default"), Heavily_Injured unified.
        (b.BREATH, "Healthy Idle", b.IN, "BREATHING/EXTRA_LIGHT/Healthy Idle/vox_breath_default_xtra_light_CROSS_in_01"),
        (b.BREATH, "Heavily Injured Idle", b.OUT,
         "BREATHING/EXTRA_LIGHT/Heavily Injured Idle/vox_breath_Heavily_Injured_xtra_light_CROSS_out_01"),
        (b.BREATH, "Heavily Injured Light", b.IN,
         "BREATHING/LIGHT/Heavily Injured Light/vox_breath_Heavily_Injured_light_CROSS_in_01"),
        (b.BREATH, "Weak Jog", b.IN, "BREATHING/MEDIUM/Weak Jog/vox_breath_weak_medium_CROSS_in_01"),
        (b.BREATH, "Injured Sprint", b.OUT, "BREATHING/HEAVY/Injured Sprint/vox_breath_injured_heavy_CROSS_out_01"),
        # Effort: "Heavily Injured" folders have no "Effort" in their name, as in the reference.
        (b.EFFORT, "Healthy Effort Heavy", b.IN,
         "BREATHING/EFFORTS/HEAVY/Healthy Effort Heavy/vox_breath_default_effort_heavy_CROSS_in_01"),
        (b.EFFORT, "Heavily Injured Light", b.OUT,
         "BREATHING/EFFORTS/LIGHT/Heavily Injured Light/vox_breath_Heavily_Injured_effort_light_CROSS_out_01"),
    ],
)
def test_breath_and_effort_names(mode, category, direction, expected):
    assert b.breath_names(cat(mode, category), "Cross", [direction], []) == [expected]


@pytest.mark.parametrize(
    ("category", "direction", "expected"),
    [
        ("Healthy Transition Heavy Medium", b.IN,
         "BREATHING/TRANSITIONS/Healthy Transition Heavy Medium/vox_breath_Normal_H2M_Inhale_CROSS_01A"),
        ("Heavily Injured Transition Medium Light", b.OUT,
         "BREATHING/TRANSITIONS/Heavily Injured Transition Medium Light/vox_breath_Heavily_Injured_M2L_Exhale_CROSS_01A"),
        # Typo fixed, plural kept.
        ("Injured Transitions Heavy Medium", b.IN,
         "BREATHING/TRANSITIONS/Injured Transitions Heavy Medium/vox_breath_Injured_H2M_Inhale_CROSS_01A"),
        # Weak transitions put in/out after the character, as in the reference.
        ("Weak Transition Medium Light", b.OUT,
         "BREATHING/TRANSITIONS/Weak Transition Medium Light/vox_breath_weak_M2L_CROSS_out_01A"),
    ],
)
def test_transition_names(category, direction, expected):
    assert b.transition_names(cat(b.TRANSITION, category), "cross", direction, 1, 1, 1, []) == [expected]


def test_same_folder_name_in_two_modes_is_told_apart_by_mode():
    assert cat(b.BREATH, "Heavily Injured Light").folder == "LIGHT"
    assert cat(b.EFFORT, "Heavily Injured Light").folder == "EFFORTS/LIGHT"
    assert b.find_category(b.BREATH, "Healthy Effort Light") is None


def test_directions():
    assert b.directions(b.ALL_IN, 3) == ["in", "in", "in"]
    assert b.directions(b.ALL_OUT, 2) == ["out", "out"]
    assert b.directions(b.COMBO_IN_FIRST, 3) == ["in", "out", "in"]
    assert b.directions(b.COMBO_OUT_FIRST, 4) == ["out", "in", "out", "in"]


def test_combo_numbers_each_direction_on_its_own():
    names = b.breath_names(cat(b.BREATH, "Healthy Jog"), "CROSS", b.directions(b.COMBO_IN_FIRST, 5), [])
    assert [n.rpartition("CROSS_")[2] for n in names] == ["in_01", "out_01", "in_02", "out_02", "in_03"]


def test_numbers_continue_after_the_session_never_missing():
    category = cat(b.EFFORT, "Weak Effort Light")
    prefix = f"{category.path}/vox_breath_weak_effort_light_CROSS_"
    existing = [f"{prefix}in_01", f"{prefix}in_14", f"{prefix}out_03", "BREATHING/OTHER/vox_breath_x_CROSS_in_40"]
    names = b.breath_names(category, "Cross", [b.IN, b.OUT, b.IN], existing)
    assert [n.rpartition("CROSS_")[2] for n in names] == ["in_15", "out_04", "in_16"]


def test_other_characters_dont_affect_numbering():
    category = cat(b.BREATH, "Healthy Light")
    existing = [f"{category.path}/vox_breath_default_light_OTHER_in_09"]
    assert b.breath_names(category, "CROSS", [b.IN], existing)[0].endswith("CROSS_in_01")


def test_numbers_past_99_keep_counting():
    category = cat(b.BREATH, "Healthy Light")
    existing = [f"{category.path}/vox_breath_default_light_CROSS_in_99"]
    assert b.breath_names(category, "CROSS", [b.IN], existing)[0].endswith("_in_100")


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
    category = cat(b.TRANSITION, "Healthy Transition Medium Light")
    prefix = f"{category.path}/vox_breath_Normal_M2L_Inhale_CROSS_"
    existing = [f"{prefix}01A", f"{prefix}02D", f"{category.path}/vox_breath_Normal_M2L_Exhale_CROSS_07A"]
    names = b.transition_names(category, "CROSS", b.IN, 5, 2, 3, existing)
    assert [n.rpartition("_")[2] for n in names] == ["03A", "03B", "03C", "04A", "04B"]


def test_more_than_26_in_a_set_is_an_error():
    with pytest.raises(b.BreathingError):
        b.transition_names(cat(b.TRANSITION, "Weak Transition Heavy Medium"), "CROSS", b.IN, 27, 1, 1, [])


def test_run_creates_one_region_per_unmuted_item_in_timeline_order():
    selected = [*items(3), FakeItem(position=10.0, length=0.5, muted=True, track_index=0)]
    project = FakeProject(list(reversed(selected)))
    result = b.run_breathing(project, cat(b.BREATH, "Healthy Idle"), "Cross", b.COMBO_OUT_FIRST, existing_regions=[])
    assert result.selected == 3
    assert [(r.start, r.name.rpartition("CROSS_")[2]) for r in result.regions] == [
        (0.0, "out_01"), (1.0, "in_01"), (2.0, "out_02"),
    ]
    assert all(r.rendered_tracks == ["MASTER"] for r in result.regions)


def test_run_transitions_use_existing_regions_and_reject_combos():
    category = cat(b.TRANSITION, "Healthy Transition Heavy Medium")
    existing = [ExistingRegion(50.0, 51.0, f"{category.path}/vox_breath_Normal_H2M_Exhale_CROSS_02B")]
    result = b.run_breathing(FakeProject(items(3)), category, "CROSS", b.ALL_OUT, 1, 3, existing)
    assert [r.name.rpartition("_")[2] for r in result.regions] == ["03A", "03B", "03C"]

    with pytest.raises(b.BreathingError):
        b.run_breathing(FakeProject(items(2)), category, "CROSS", b.COMBO_IN_FIRST, existing_regions=[])


def test_invalid_sets_create_nothing():
    project = FakeProject(items(7))
    with pytest.raises(b.BreathingError):
        b.run_breathing(project, cat(b.TRANSITION, "Weak Transition Heavy Medium"), "CROSS", b.ALL_IN, 3, 4, [])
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

    dialog._marker = "Weak Transition Medium Light"
    dialog.mode_combo.setCurrentText(b.TRANSITION)
    assert dialog.category_field.value() == "Weak Transition Medium Light"
    assert [dialog.direction_combo.itemText(i) for i in range(dialog.direction_combo.count())] == [
        "All Inhale", "All Exhale",
    ]
    assert not dialog.sets_row.isHidden()


def test_items_already_in_this_category_are_skipped_and_numbering_continues():
    category = cat(b.BREATH, "Healthy Light")
    project = FakeProject(items(3))
    first = b.run_breathing(project, category, "CROSS", b.ALL_IN, existing_regions=[])
    assert len(first.regions) == 3

    existing = [ExistingRegion(r.start, r.end, r.name) for r in project.created_regions]
    project.selected_items = [*items(3), FakeItem(position=9.0, length=0.5, muted=False, track_index=0)]
    second = b.run_breathing(project, category, "CROSS", b.ALL_IN, existing_regions=existing)
    assert second.already_named_items == 3
    assert [r.name.rpartition("CROSS_")[2] for r in second.regions] == ["in_04"]


def test_a_region_in_another_category_doesnt_skip_the_item():
    other = cat(b.BREATH, "Weak Light")
    existing = [ExistingRegion(0.0, 0.5, f"{other.path}/vox_breath_weak_light_CROSS_in_01")]
    result = b.run_breathing(FakeProject(items(1)), cat(b.BREATH, "Healthy Light"), "CROSS", b.ALL_IN, 1, 1, existing)
    assert result.already_named_items == 0 and len(result.regions) == 1


def test_sets_apply_to_the_items_left_after_skipping():
    category = cat(b.TRANSITION, "Healthy Transition Heavy Medium")
    existing = [ExistingRegion(0.0, 0.5, f"{category.path}/vox_breath_Normal_H2M_Inhale_CROSS_01A")]
    result = b.run_breathing(FakeProject(items(5)), category, "CROSS", b.ALL_IN, 2, 2, existing)
    assert result.already_named_items == 1
    assert [r.name.rpartition("_")[2] for r in result.regions] == ["02A", "02B", "03A", "03B"]


# --- Breath mode shows Extra Light / Light / Medium / Heavy; folders keep Idle / Light / Jog / Sprint ---


def test_breath_mode_lists_intensity_names_not_folder_names():
    labels = b.labels_for(b.BREATH)
    assert labels[:4] == ["Healthy Extra Light", "Weak Extra Light", "Injured Extra Light", "Heavily Injured Extra Light"]
    assert {"Healthy Light", "Healthy Medium", "Heavily Injured Heavy"} <= set(labels)
    assert not any(word in label for label in labels for word in ("Idle", "Jog", "Sprint"))


@pytest.mark.parametrize(
    ("shown", "folder"),
    [("Healthy Extra Light", "EXTRA_LIGHT/Healthy Idle"), ("Weak Light", "LIGHT/Weak Light"),
     ("Injured Medium", "MEDIUM/Injured Jog"), ("Heavily Injured Heavy", "HEAVY/Heavily Injured Sprint")],
)
def test_region_folders_and_files_keep_the_reference_names(shown, folder):
    category = cat(b.BREATH, shown)
    assert category.path == f"BREATHING/{folder}"
    assert b.find_category(b.BREATH, category.name) is category  # the folder name finds it too


def test_effort_and_transition_names_are_unchanged():
    assert b.labels_for(b.EFFORT) == [c.name for c in b.categories_for(b.EFFORT)]
    assert b.labels_for(b.TRANSITION) == [c.name for c in b.categories_for(b.TRANSITION)]
    assert b.search_aliases(b.EFFORT) == {} and b.search_aliases(b.TRANSITION) == {}


def test_old_names_find_the_new_ones_in_search_but_are_never_listed():
    from tnm_vofx.region_tool.fuzzy import best_matches

    labels, aliases = b.labels_for(b.BREATH), b.search_aliases(b.BREATH)
    assert best_matches("Healthy Jog", labels, aliases=aliases)[0] == "Healthy Medium"
    assert best_matches("weak sprint", labels, aliases=aliases)[0] == "Weak Heavy"
    assert best_matches("Injured Idle", labels, aliases=aliases)[0] == "Injured Extra Light"
    assert best_matches("Healthy Light", labels, aliases=aliases)[0] == "Healthy Light"
    assert best_matches("Healthy Medium", labels, aliases=aliases)[0] == "Healthy Medium"
    for query in ("", "Healthy Jog", "jog"):
        assert set(best_matches(query, labels, aliases=aliases, limit=50)) <= set(labels)


def test_markers_with_old_names_pre_fill_the_new_ones():
    from tnm_vofx.region_tool.reaper_actions import suggest_from_marker

    labels, aliases = b.labels_for(b.BREATH), b.search_aliases(b.BREATH)
    assert suggest_from_marker("Healthy Jog", labels, aliases) == "Healthy Medium"
    assert suggest_from_marker("Heavily Injured Sprint", labels, aliases) == "Heavily Injured Heavy"
    assert suggest_from_marker("Weak Extra Light", labels, aliases) == "Weak Extra Light"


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


def _tails(names):
    return [n.rpartition("CROSS_")[2] for n in names]


def test_pre_existing_starts_numbering_after_it():
    names = b.breath_names(cat(b.BREATH, "Healthy Light"), "CROSS", [b.IN, b.IN], [], pre_existing=5)
    assert _tails(names) == ["in_06", "in_07"]


def test_pre_existing_continues_after_session_regions_numbered_after_it():
    category = cat(b.BREATH, "Healthy Light")
    prefix = f"{category.path}/vox_breath_default_light_CROSS_in_"
    existing = [f"{prefix}06", f"{prefix}07", f"{prefix}08"]
    assert _tails(b.breath_names(category, "CROSS", [b.IN], existing, pre_existing=5)) == ["in_09"]
    assert b.overlapping_pre_existing(category, "CROSS", [b.IN], existing, 5) == []


def test_session_numbers_inside_pre_existing_are_counted_after_it_and_reported():
    category = cat(b.BREATH, "Healthy Light")
    prefix = f"{category.path}/vox_breath_default_light_CROSS_in_"
    existing = [f"{prefix}01", f"{prefix}02", f"{prefix}03"]
    assert _tails(b.breath_names(category, "CROSS", [b.IN], existing, pre_existing=5)) == ["in_09"]
    assert b.overlapping_pre_existing(category, "CROSS", [b.IN], existing, 5) == [
        "vox_breath_default_light_CROSS_in_01",
        "vox_breath_default_light_CROSS_in_02",
        "vox_breath_default_light_CROSS_in_03",
    ]


def test_pre_existing_applies_to_each_direction_in_a_combo():
    category = cat(b.BREATH, "Healthy Light")
    existing = [f"{category.path}/vox_breath_default_light_CROSS_out_06"]
    names = b.breath_names(category, "CROSS", b.directions(b.COMBO_IN_FIRST, 4), existing, pre_existing=5)
    assert _tails(names) == ["in_06", "out_07", "in_07", "out_08"]


def test_run_breathing_ignores_pre_existing_for_transitions():
    category = cat(b.TRANSITION, "Healthy Transition Heavy Medium")
    result = b.run_breathing(FakeProject(items(2)), category, "CROSS", b.ALL_IN, 1, 2, [], pre_existing=5)
    assert [r.name.rpartition("_")[2] for r in result.regions] == ["01A", "01B"]
    assert result.overlapping_pre_existing == []


def test_run_breathing_reports_overlap():
    category = cat(b.EFFORT, "Weak Effort Light")
    existing = [ExistingRegion(50.0, 51.0, f"{category.path}/vox_breath_weak_effort_light_CROSS_in_02")]
    result = b.run_breathing(FakeProject(items(1)), category, "CROSS", b.ALL_IN, existing_regions=existing, pre_existing=3)
    assert _tails(result.names) == ["in_05"]
    assert result.overlapping_pre_existing == ["vox_breath_weak_effort_light_CROSS_in_02"]


def test_dialog_hides_pre_existing_for_transitions_and_shows_saved_counts(qtbot):
    from tnm_vofx.region_tool.gui.breathing_dialog import BreathingDialog
    from tnm_vofx.region_tool.settings import PRE_EXISTING_BREATHING, pre_existing_key

    dialog = BreathingDialog(open_ingestion_dialog_callback=lambda: None)
    qtbot.addWidget(dialog)
    category = cat(b.BREATH, "Healthy Light")
    dialog._pre_existing = {pre_existing_key(PRE_EXISTING_BREATHING, "Cross", category.path): 4}

    dialog.mode_combo.setCurrentText(b.BREATH)
    dialog.character_field.set_value("CROSS")
    dialog.category_field.set_value(category.label)
    assert dialog.pre_existing_spin.value() == 4
    assert not dialog.pre_existing_row.isHidden()

    dialog.character_field.set_value("Someone Else")
    assert dialog.pre_existing_spin.value() == 0

    dialog.mode_combo.setCurrentText(b.TRANSITION)
    assert dialog.pre_existing_row.isHidden()
