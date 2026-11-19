"""Core region-naming business logic, operating on a live reapy Project.

Kept free of FastAPI/Qt imports so it's unit-testable against fake Project/Item
stand-ins (see tests/test_reaper_actions.py) without a running Reaper.
"""

import logging
from dataclasses import dataclass

logger = logging.getLogger("tnm_vofx.region_tool.reaper_actions")


@dataclass
class RegionAssignment:
    item: object
    dlgid: str


def get_unmuted_selected_items_sorted(project) -> list:
    """Selected items, unmuted only, sorted chronologically (ties broken by track order)."""
    items = [item for item in project.selected_items if not item.get_info_value("B_MUTE")]

    def sort_key(item):
        track = item.track
        track_index = track.index if track.index is not None else -1
        return (item.position, track_index)

    return sorted(items, key=sort_key)


def pair_items_with_dlgids(items: list, dlgids: list[str]) -> list[RegionAssignment]:
    """Zip chronological items with spreadsheet-row-ordered DLGIDs, positionally.

    Extra items beyond the DLGID list get no region; extra DLGIDs beyond the
    item list are simply unused. Both are expected, not errors.
    """
    return [RegionAssignment(item=item, dlgid=dlgid) for item, dlgid in zip(items, dlgids)]


def create_regions(project, assignments: list[RegionAssignment]) -> list:
    """Create one region per assignment, spanning the item's start/end, named from DLGID.

    Adds the Master track to each new region's Region Render Matrix entry.
    """
    master = project.master_track
    created = []
    for assignment in assignments:
        item = assignment.item
        start = item.position
        end = item.position + item.length
        region = project.add_region(start=start, end=end, name=assignment.dlgid)
        region.add_rendered_track(master)
        created.append(region)
        logger.info("Created region %r [%s, %s]", assignment.dlgid, start, end)
    return created


def run_region_naming(project, dlgids_in_spreadsheet_order: list[str]) -> list:
    """Full pipeline: select -> filter unmuted -> sort -> pair -> create regions."""
    items = get_unmuted_selected_items_sorted(project)
    assignments = pair_items_with_dlgids(items, dlgids_in_spreadsheet_order)
    return create_regions(project, assignments)
