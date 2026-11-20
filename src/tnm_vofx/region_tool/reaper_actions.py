"""Core region-naming business logic, operating on a live reapy Project.

Kept free of FastAPI/Qt imports so it's unit-testable against fake Project/Item
stand-ins (see tests/test_reaper_actions.py) without a running Reaper.

Every unmuted selected item gets a region spanning it, in timeline order. The
names come from the spreadsheet's DLG IDs (rows matching Character+Category,
in sheet order) for as long as there are IDs; the remaining items are named
MISSING_1, MISSING_2, ... Each name is prefixed with the category:

    <Category>/<DLG ID or MISSING_n>
    <Word>/<Category without Word>/<DLG ID or MISSING_n>

The second form applies when the category contains a "folder word" (any
capitalization) from the machine-wide list in Configure Spreadsheet -- by
default just "Mantle". If several listed words appear, the first one in the
list wins.
"""

import logging
import re
from dataclasses import dataclass

logger = logging.getLogger("tnm_vofx.region_tool.reaper_actions")

_SEPARATOR = r"[_\-\s]"
DEFAULT_FOLDER_WORDS = ("Mantle",)


@dataclass
class RegionAssignment:
    item: object
    name: str


def category_prefix(category: str, folder_words=DEFAULT_FOLDER_WORDS) -> str:
    """The region-name prefix for a category (examples with folder word "Mantle").

    "LightAttack"        -> "LightAttack"
    "HeavyMantleExit"    -> "Mantle/HeavyExit"
    "Heavy_Mantle_Exit"  -> "Mantle/Heavy_Exit"   (one separator kept between the remaining words)
    "Mantle_Exit"        -> "Mantle/Exit"         (no separator left dangling)
    "Mantle"             -> "Mantle"

    The folder is spelled as the word is written in the list; the first listed
    word found in the category is used.
    """
    category = category.strip()
    for word in folder_words:
        word = word.strip()
        if not word:
            continue
        # The word (any capitalization) with the separators on either side, so they can be tidied.
        pattern = re.compile(rf"({_SEPARATOR}*){re.escape(word)}({_SEPARATOR}*)", re.IGNORECASE)
        if pattern.search(category):
            rest = _remove_word(pattern, category)
            return f"{word}/{rest}" if rest else word
    return category


def _remove_word(pattern: re.Pattern, category: str) -> str:
    def tidy(match: re.Match) -> str:
        before, after = match.group(1), match.group(2)
        at_edge = match.start() == 0 or match.end() == len(category)
        # Between two remaining words: keep one separator if there was one on
        # either side ("Heavy_MantleExit" -> "Heavy_Exit"), none if "Mantle"
        # was glued on ("HeavyMantleExit" -> "HeavyExit"). At an edge: drop them.
        return "" if at_edge else (before or after)[:1]

    return pattern.sub(tidy, category).strip("_- ")


def region_names(
    category: str, dlgids: list[str], count: int, folder_words=DEFAULT_FOLDER_WORDS
) -> list[str]:
    """Names for `count` regions: DLG IDs while they last, then MISSING_1, MISSING_2, ..."""
    prefix = category_prefix(category, folder_words)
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


def assign_names(
    items: list, category: str, dlgids: list[str], folder_words=DEFAULT_FOLDER_WORDS
) -> list[RegionAssignment]:
    """One assignment per item, in the given (chronological) order."""
    names = region_names(category, dlgids, len(items), folder_words)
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


def run_region_naming(
    project, category: str, dlgids_in_spreadsheet_order: list[str], folder_words=DEFAULT_FOLDER_WORDS
) -> NamingResult:
    """Full pipeline: selected unmuted items -> chronological -> named -> regions."""
    items = get_unmuted_selected_items_sorted(project)
    assignments = assign_names(items, category, dlgids_in_spreadsheet_order, folder_words)
    regions = create_regions(project, assignments)
    named = min(len(items), len(dlgids_in_spreadsheet_order))
    return NamingResult(
        regions=regions,
        named_from_sheet=named,
        missing=len(items) - named,
        unused_dlgids=len(dlgids_in_spreadsheet_order) - named,
    )
