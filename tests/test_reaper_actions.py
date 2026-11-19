"""Unit tests for reaper_actions.py against fake reapy-shaped objects (no live Reaper needed)."""

from tnm_vofx.region_tool.reaper_actions import (
    create_regions,
    get_unmuted_selected_items_sorted,
    pair_items_with_dlgids,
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


def test_pair_truncates_to_shorter_list():
    items = [object(), object(), object()]
    dlgids = ["A", "B"]
    pairs = pair_items_with_dlgids(items, dlgids)
    assert len(pairs) == 2
    assert pairs[0].item is items[0] and pairs[0].dlgid == "A"
    assert pairs[1].item is items[1] and pairs[1].dlgid == "B"


def test_pair_handles_more_dlgids_than_items():
    items = [object()]
    dlgids = ["A", "B", "C"]
    pairs = pair_items_with_dlgids(items, dlgids)
    assert len(pairs) == 1


def test_create_regions_spans_item_and_adds_master_to_matrix():
    item = FakeItem(position=10.0, length=4.0, muted=False, track_index=0)
    project = FakeProject([item])
    from tnm_vofx.region_tool.reaper_actions import RegionAssignment

    regions = create_regions(project, [RegionAssignment(item=item, dlgid="DLG_001")])
    assert len(regions) == 1
    region = regions[0]
    assert region.start == 10.0
    assert region.end == 14.0
    assert region.name == "DLG_001"
    assert region.rendered_tracks == ["MASTER"]


def test_run_region_naming_end_to_end():
    unmuted_1 = FakeItem(position=1.0, length=2.0, muted=False, track_index=0)
    unmuted_2 = FakeItem(position=5.0, length=1.0, muted=False, track_index=1)
    muted = FakeItem(position=3.0, length=1.0, muted=True, track_index=0)
    project = FakeProject([unmuted_1, muted, unmuted_2])

    regions = run_region_naming(project, ["Char_Light_001", "Char_Light_002"])

    assert [r.name for r in regions] == ["Char_Light_001", "Char_Light_002"]
    assert regions[0].start == 1.0
    assert regions[1].start == 5.0
