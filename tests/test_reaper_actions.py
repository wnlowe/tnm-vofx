"""Unit tests for reaper_actions.py against fake reapy-shaped objects (no live Reaper needed)."""

import pytest

from tnm_vofx.region_tool.reaper_actions import (
    RegionAssignment,
    character_folder,
    create_regions,
    get_unmuted_selected_items_sorted,
    region_folder,
    region_names,
    run_region_naming,
)


class FakeTrack:
    def __init__(self, index):
        self.index = index


class FakeItem:
    def __init__(self, position, length, muted, track_index):
        self.position = position
        self.length = length
        self._muted = muted
        self.track = FakeTrack(track_index)

    def get_info_value(self, key):
        if key == "B_MUTE":
            return 1.0 if self._muted else 0.0
        raise KeyError(key)


class FakeRegion:
    def __init__(self, start, end, name):
        self.start = start
        self.end = end
        self.name = name
        self.rendered_tracks = []

    def add_rendered_track(self, track):
        self.rendered_tracks.append(track)


class FakeProject:
    def __init__(self, selected_items):
        self.selected_items = selected_items
        self.master_track = "MASTER"
        self.created_regions = []

    def add_region(self, start, end, name=""):
        region = FakeRegion(start, end, name)
        self.created_regions.append(region)
        return region


def test_filters_muted_items():
    items = [
        FakeItem(position=1.0, length=1.0, muted=True, track_index=0),
        FakeItem(position=2.0, length=1.0, muted=False, track_index=0),
    ]
    project = FakeProject(items)
    result = get_unmuted_selected_items_sorted(project)
    assert result == [items[1]]


def test_sorts_chronologically_with_track_tiebreak():
    item_a = FakeItem(position=5.0, length=1.0, muted=False, track_index=0)
    item_b = FakeItem(position=1.0, length=1.0, muted=False, track_index=0)
    item_c = FakeItem(position=1.0, length=1.0, muted=False, track_index=0 - 1)  # earlier track, same position
    # same position as item_c but later track -> should sort after item_c
    item_d = FakeItem(position=1.0, length=1.0, muted=False, track_index=2)
    project = FakeProject([item_a, item_b, item_c, item_d])
    result = get_unmuted_selected_items_sorted(project)
    assert result == [item_c, item_b, item_d, item_a]


@pytest.mark.parametrize(
    ("character", "expected"),
    [("MALE_01", "MALE_01"), ("Male 01", "MALE_01"), ("  male   01 ", "MALE_01"), ("Bob", "BOB")],
)
def test_character_folder_is_uppercase_with_underscores(character, expected):
    assert character_folder(character) == expected


def test_region_folder_uses_the_category_exactly_as_in_the_sheet():
    assert region_folder("Male 01", "ExtraLightMantle") == "MALE_01/VOX/MALE_01_ExtraLightMantle"
    assert region_folder("MALE_01", " Grapple Normal ") == "MALE_01/VOX/MALE_01_Grapple Normal"


def test_names_use_dlgids_then_missing_counted_from_one():
    # 8 items, 5 IDs: items 6-8 are MISSING_1..3.
    names = region_names("Bob", "Taunt", ["A", "B", "C", "D", "E"], 8)
    assert names == [
        "BOB/VOX/BOB_Taunt/A",
        "BOB/VOX/BOB_Taunt/B",
        "BOB/VOX/BOB_Taunt/C",
        "BOB/VOX/BOB_Taunt/D",
        "BOB/VOX/BOB_Taunt/E",
        "BOB/VOX/BOB_Taunt/MISSING_Bob_Taunt_1",
        "BOB/VOX/BOB_Taunt/MISSING_Bob_Taunt_2",
        "BOB/VOX/BOB_Taunt/MISSING_Bob_Taunt_3",
    ]


def test_names_with_mantle_category_and_no_ids():
    # No "Mantle/..." folder any more: the whole category names the folder; MISSING names are unchanged.
    assert region_names("Male 01", "HeavyMantleExit", [], 2) == [
        "MALE_01/VOX/MALE_01_HeavyMantleExit/MISSING_Male 01_HeavyMantleExit_1",
        "MALE_01/VOX/MALE_01_HeavyMantleExit/MISSING_Male 01_HeavyMantleExit_2",
    ]


def test_names_with_more_ids_than_items():
    assert region_names("Bob", "Taunt", ["A", "B", "C"], 1) == ["BOB/VOX/BOB_Taunt/A"]


def test_create_regions_spans_item_and_adds_master_to_matrix():
    item = FakeItem(position=10.0, length=4.0, muted=False, track_index=0)
    project = FakeProject([item])

    regions = create_regions(project, [RegionAssignment(item=item, name="Taunt/DLG_001")])
    assert len(regions) == 1
    region = regions[0]
    assert region.start == 10.0
    assert region.end == 14.0
    assert region.name == "Taunt/DLG_001"
    assert region.rendered_tracks == ["MASTER"]


def test_every_unmuted_item_gets_a_region_even_without_ids():
    items = [FakeItem(position=float(i), length=1.0, muted=False, track_index=0) for i in (3, 1, 2)]
    muted = FakeItem(position=0.5, length=1.0, muted=True, track_index=0)
    project = FakeProject([*items, muted])

    result = run_region_naming(project, "Bob", "HeavyMantleExit", ["DLG_1"], existing_regions=[])

    assert [(r.start, r.name) for r in result.regions] == [
        (1.0, "BOB/VOX/BOB_HeavyMantleExit/DLG_1"),
        (2.0, "BOB/VOX/BOB_HeavyMantleExit/MISSING_Bob_HeavyMantleExit_1"),
        (3.0, "BOB/VOX/BOB_HeavyMantleExit/MISSING_Bob_HeavyMantleExit_2"),
    ]
    assert (result.named_from_sheet, result.missing, result.unused_dlgids) == (1, 2, 0)


def test_run_reports_unused_ids():
    project = FakeProject([FakeItem(position=1.0, length=2.0, muted=False, track_index=0)])
    result = run_region_naming(project, "Bob", "Taunt", ["A", "B", "C"], existing_regions=[])
    assert [r.name for r in result.regions] == ["BOB/VOX/BOB_Taunt/A"]
    assert (result.named_from_sheet, result.missing, result.unused_dlgids) == (1, 0, 2)


def test_nothing_selected_creates_nothing():
    result = run_region_naming(FakeProject([]), "Bob", "Taunt", ["A"], existing_regions=[])
    assert result.regions == [] and result.missing == 0
