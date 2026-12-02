"""Regions already in the session: their DLG IDs, MISSING numbers and items are not reused."""

import contextlib

import pytest

from tests.test_reaper_actions import FakeItem, FakeProject
from tnm_vofx.region_tool import reaper_actions
from tnm_vofx.region_tool.reaper_actions import (
    ExistingRegion,
    read_existing_regions,
    run_region_naming,
)


def items_at(*positions):
    return [FakeItem(position=float(p), length=1.0, muted=False, track_index=0) for p in positions]


def names(result):
    return [r.name for r in result.regions]


def test_ids_already_in_session_are_skipped():
    existing = [
        ExistingRegion(50.0, 51.0, "BOB/VOX/BOB_HeavyMantleExit/DLG_002"),
        ExistingRegion(60.0, 61.0, "SomethingElse/dlg_004"),  # IDs are unique: any region, any capitalization
    ]
    project = FakeProject(items_at(1, 2, 3))
    result = run_region_naming(
        project, "Bob", "HeavyMantleExit", ["DLG_001", "DLG_002", "DLG_003", "DLG_004"], existing
    )
    assert names(result) == [
        "BOB/VOX/BOB_HeavyMantleExit/DLG_001",
        "BOB/VOX/BOB_HeavyMantleExit/DLG_003",
        "BOB/VOX/BOB_HeavyMantleExit/MISSING_Bob_HeavyMantleExit_1",
    ]
    assert result.ids_in_session == ["DLG_002", "DLG_004"]
    assert (result.named_from_sheet, result.missing, result.unused_dlgids) == (2, 1, 0)


def test_missing_numbers_continue_after_existing_ones_in_the_same_folder():
    existing = [
        ExistingRegion(50.0, 51.0, "BOB/VOX/BOB_Taunt/MISSING_Bob_Taunt_1"),
        ExistingRegion(52.0, 53.0, "bob/vox/bob_taunt/missing_bob_taunt_4"),
        ExistingRegion(54.0, 55.0, "BOB/VOX/BOB_Celebrate/MISSING_Bob_Celebrate_9"),  # other category: doesn't count
        ExistingRegion(56.0, 57.0, "ANN/VOX/ANN_Taunt/MISSING_Ann_Taunt_7"),  # other character: doesn't count
    ]
    result = run_region_naming(FakeProject(items_at(1, 2)), "Bob", "Taunt", [], existing_regions=existing)
    assert names(result) == ["BOB/VOX/BOB_Taunt/MISSING_Bob_Taunt_5", "BOB/VOX/BOB_Taunt/MISSING_Bob_Taunt_6"]
    assert result.first_missing == 5


def test_items_already_covered_by_this_category_are_skipped():
    existing = [
        ExistingRegion(1.0, 2.0, "BOB/VOX/BOB_Taunt/DLG_001"),  # exactly item 1
        ExistingRegion(1.5, 4.0005, "BOB/VOX/BOB_Taunt/MISSING_Bob_Taunt_1"),  # covers item 3 (within tolerance)
        ExistingRegion(4.9, 6.1, "BOB/VOX/BOB_Celebrate/DLG_009"),  # item 5 covered, but by another category
    ]
    project = FakeProject(items_at(1, 2, 3, 5))
    result = run_region_naming(project, "Bob", "Taunt", ["DLG_001", "DLG_002"], existing_regions=existing)
    assert [(r.start, r.name) for r in result.regions] == [(5.0, "BOB/VOX/BOB_Taunt/DLG_002")]
    assert result.selected == 4
    assert result.already_named_items == 3


def test_running_twice_on_the_same_items_creates_nothing_new():
    project = FakeProject(items_at(1, 2, 3))
    first = run_region_naming(project, "Bob", "Taunt", ["A", "B"], existing_regions=[])
    assert names(first) == ["BOB/VOX/BOB_Taunt/A", "BOB/VOX/BOB_Taunt/B", "BOB/VOX/BOB_Taunt/MISSING_Bob_Taunt_1"]

    existing = [ExistingRegion(r.start, r.end, r.name) for r in project.created_regions]
    second = run_region_naming(project, "Bob", "Taunt", ["A", "B"], existing_regions=existing)
    assert second.regions == []
    assert second.already_named_items == 3
    assert second.ids_in_session == ["A", "B"]


def test_adding_more_items_later_continues_the_names():
    project = FakeProject(items_at(1, 2))
    run_region_naming(project, "Bob", "Taunt", ["A"], existing_regions=[])  # A, MISSING_Bob_Taunt_1
    existing = [ExistingRegion(r.start, r.end, r.name) for r in project.created_regions]

    project.selected_items = items_at(1, 2, 7, 8)
    result = run_region_naming(project, "Bob", "Taunt", ["A", "B"], existing_regions=existing)
    assert names(result) == ["BOB/VOX/BOB_Taunt/B", "BOB/VOX/BOB_Taunt/MISSING_Bob_Taunt_2"]


def test_read_existing_regions_keeps_regions_only(monkeypatch):
    import reapy
    from reapy import reascript_api

    # (retval, proj, idx, isrgn, pos, rgnend, name, number), as Reaper returns them
    table = [
        (1, "P", 0, 0, 0.5, 0.0, "a marker", 1),
        (1, "P", 1, 1, 1.0, 2.0, "Taunt/A", 1),
        (1, "P", 2, 1, 3.0, 4.5, b"Mantle/Exit/B", 2),
    ]
    monkeypatch.setattr(reapy, "inside_reaper", contextlib.nullcontext)
    monkeypatch.setattr(reascript_api, "EnumProjectMarkers2", lambda proj, i, *_: table[i], raising=False)

    class Project:
        id = "P"
        n_regions = 2
        n_markers = 1

    assert read_existing_regions(Project()) == [
        ExistingRegion(1.0, 2.0, "Taunt/A"),
        ExistingRegion(3.0, 4.5, "Mantle/Exit/B"),
    ]


@pytest.mark.parametrize(("name", "folder", "tail"), [("A/B/C_1", "a/b", "c_1"), ("Plain", "", "plain")])
def test_region_name_parts(name, folder, tail):
    region = reaper_actions.ExistingRegion(0, 1, name)
    assert (region.folder, region.tail) == (folder, tail)


def test_read_markers_keeps_markers_only(monkeypatch):
    import reapy
    from reapy import reascript_api

    table = [
        (1, "P", 0, 0, 0.5, 0.0, "Taunt", 1),
        (1, "P", 1, 1, 1.0, 2.0, "Taunt/A", 1),
        (1, "P", 2, 0, 3.0, 0.0, b"Heavy Exit", 2),
    ]
    monkeypatch.setattr(reapy, "inside_reaper", contextlib.nullcontext)
    monkeypatch.setattr(reascript_api, "EnumProjectMarkers2", lambda proj, i, *_: table[i], raising=False)

    class Project:
        id = "P"
        n_regions = 1
        n_markers = 2

    assert reaper_actions.read_markers(Project()) == [(0.5, "Taunt"), (3.0, "Heavy Exit")]


def test_closest_marker_before_picks_the_last_one_at_or_before():
    markers = [(5.0, "Later"), (1.0, "First"), (3.0, "Closest"), (3.5, "  ")]
    assert reaper_actions.closest_marker_before(4.0, markers) == "Closest"
    assert reaper_actions.closest_marker_before(5.0, markers) == "Later"  # exactly on the item counts
    assert reaper_actions.closest_marker_before(0.5, markers) is None
    assert reaper_actions.closest_marker_before(4.0, []) is None


def test_first_selected_item_position_ignores_muted_items():
    project = FakeProject([FakeItem(1.0, 1.0, True, 0), FakeItem(4.0, 1.0, False, 0), FakeItem(2.0, 1.0, False, 1)])
    assert reaper_actions.first_selected_item_position(project) == 2.0
    assert reaper_actions.first_selected_item_position(FakeProject([])) is None


# --- Pre-existing: DLG IDs made outside this session ----------------------------


def test_pre_existing_skips_the_first_ids_in_sheet_order_and_lists_them():
    existing = [ExistingRegion(50.0, 51.0, "BOB/VOX/BOB_Taunt/B")]
    result = run_region_naming(
        FakeProject(items_at(1, 2)), "Bob", "Taunt", ["A", "B", "C", "D", "E"], existing_regions=existing, pre_existing=2
    )
    assert names(result) == ["BOB/VOX/BOB_Taunt/C", "BOB/VOX/BOB_Taunt/D"]
    assert result.ids_pre_existing == ["A", "B"]
    assert result.ids_in_session == []  # B counts as pre-existing, not reported twice
    assert result.unused_dlgids == 1


def test_pre_existing_still_skips_session_ids_further_down():
    existing = [ExistingRegion(50.0, 51.0, "BOB/VOX/BOB_Taunt/D")]
    result = run_region_naming(
        FakeProject(items_at(1, 2)), "Bob", "Taunt", ["A", "B", "C", "D", "E"], existing_regions=existing, pre_existing=2
    )
    assert names(result) == ["BOB/VOX/BOB_Taunt/C", "BOB/VOX/BOB_Taunt/E"]
    assert result.ids_in_session == ["D"]


def test_pre_existing_past_the_ids_never_shifts_missing_numbers():
    existing = [ExistingRegion(50.0, 51.0, "BOB/VOX/BOB_Taunt/MISSING_Bob_Taunt_1")]
    result = run_region_naming(
        FakeProject(items_at(1, 2)), "Bob", "Taunt", ["A", "B", "C"], existing_regions=existing, pre_existing=5
    )
    assert names(result) == ["BOB/VOX/BOB_Taunt/MISSING_Bob_Taunt_2", "BOB/VOX/BOB_Taunt/MISSING_Bob_Taunt_3"]
    assert result.ids_pre_existing == ["A", "B", "C"]
    assert (result.named_from_sheet, result.missing, result.unused_dlgids) == (0, 2, 0)


def test_pre_existing_zero_changes_nothing():
    result = run_region_naming(FakeProject(items_at(1)), "Bob", "Taunt", ["A"], existing_regions=[], pre_existing=0)
    assert names(result) == ["BOB/VOX/BOB_Taunt/A"]
    assert result.ids_pre_existing == []
