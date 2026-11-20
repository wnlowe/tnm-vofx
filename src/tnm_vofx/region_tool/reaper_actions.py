"""Core region-naming business logic, operating on a live reapy Project.

Kept free of FastAPI/Qt imports so it's unit-testable against fake Project/Item
stand-ins (see tests/test_reaper_actions.py) without a running Reaper.

Every unmuted selected item gets a region spanning it, in timeline order. The
names come from the spreadsheet's DLG IDs (rows matching Character+Category,
in sheet order) for as long as there are IDs; the remaining items are named
MISSING_1, MISSING_2, ... Each name is prefixed with the category:

    <Category>/<DLG ID or MISSING_n>
    Mantle/<Category without "Mantle">/<DLG ID or MISSING_n>   (category contains "Mantle", any case)
"""

import logging
import re
from dataclasses import dataclass

logger = logging.getLogger("tnm_vofx.region_tool.reaper_actions")

_SEPARATOR = r"[_\-\s]"
# "Mantle" (any capitalization) with the separators on either side, so they can be tidied.
_MANTLE_RE = re.compile(rf"({_SEPARATOR}*)mantle({_SEPARATOR}*)", re.IGNORECASE)


@dataclass
class RegionAssignment:
    item: object
    name: str


def category_prefix(category: str) -> str:
    """The region-name prefix for a category.

    "LightAttack"        -> "LightAttack"
    "HeavyMantleExit"    -> "Mantle/HeavyExit"
    "Heavy_Mantle_Exit"  -> "Mantle/Heavy_Exit"   (one separator kept between the remaining words)
    "Mantle_Exit"        -> "Mantle/Exit"         (no separator left dangling)
    "Mantle"             -> "Mantle"
    """
    category = category.strip()
    if not _MANTLE_RE.search(category):
        return category

    def tidy(match: re.Match) -> str:
        before, after = match.group(1), match.group(2)
        at_edge = match.start() == 0 or match.end() == len(category)
        # Between two remaining words: keep one separator if there was one on
        # either side ("Heavy_MantleExit" -> "Heavy_Exit"), none if "Mantle"
        # was glued on ("HeavyMantleExit" -> "HeavyExit"). At an edge: drop them.
        return "" if at_edge else (before or after)[:1]

    rest = _MANTLE_RE.sub(tidy, category).strip("_- ")
    return f"Mantle/{rest}" if rest else "Mantle"


def region_names(category: str, dlgids: list[str], count: int) -> list[str]:
    """Names for `count` regions: DLG IDs while they last, then MISSING_1, MISSING_2, ..."""
    prefix = category_prefix(category)
    names = []
    for index in range(count):
        tail = dlgids[index] if index < len(dlgids) else f"MISSING_{index - len(dlgids) + 1}"
        names.append(f"{prefix}/{tail}")
    return names


def get_unmuted_selected_items_sorted(project) -> list:
    """Selected items, unmuted only, sorted chronologically (ties broken by track order)."""
    items = [item for item in project.selected_items if not item.get_info_value("B_MUTE")]

    def sort_key(item):
        track = item.track
        track_index = track.index if track.index is not None else -1
        return (item.position, track_index)

    return sorted(items, key=sort_key)


def assign_names(items: list, category: str, dlgids: list[str]) -> list[RegionAssignment]:
    """One assignment per item, in the given (chronological) order."""
    names = region_names(category, dlgids, len(items))
    return [RegionAssignment(item=item, name=name) for item, name in zip(items, names)]


def create_regions(project, assignments: list[RegionAssignment]) -> list:
    """Create one region per assignment, spanning the item's start/end.

    Adds the Master track to each new region's Region Render Matrix entry.
    """
    master = project.master_track
    created = []
    for assignment in assignments:
        item = assignment.item
        start = item.position
        end = item.position + item.length
        region = project.add_region(start=start, end=end, name=assignment.name)
        region.add_rendered_track(master)
        created.append(region)
        logger.info("Created region %r [%s, %s]", assignment.name, start, end)
    return created


@dataclass
class NamingResult:
    regions: list
    named_from_sheet: int  # regions that got a DLG ID
    missing: int  # regions named MISSING_n
    unused_dlgids: int  # DLG IDs left over (more IDs than items)


def run_region_naming(project, category: str, dlgids_in_spreadsheet_order: list[str]) -> NamingResult:
    """Full pipeline: selected unmuted items -> chronological -> named -> regions."""
    items = get_unmuted_selected_items_sorted(project)
    assignments = assign_names(items, category, dlgids_in_spreadsheet_order)
    regions = create_regions(project, assignments)
    named = min(len(items), len(dlgids_in_spreadsheet_order))
    return NamingResult(
        regions=regions,
        named_from_sheet=named,
        missing=len(items) - named,
        unused_dlgids=len(dlgids_in_spreadsheet_order) - named,
    )
