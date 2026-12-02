"""Core region-naming business logic, operating on a live reapy Project.

Kept free of FastAPI/Qt imports so it's unit-testable against fake Project/Item
stand-ins (see tests/test_reaper_actions.py) without a running Reaper.

Every unmuted selected item gets a region spanning it, in timeline order. The
names come from the spreadsheet's DLG IDs (rows matching Character+Category,
in sheet order) for as long as there are IDs; the remaining items are named
MISSING_<Character>_<Category>_1, _2, ... Each name is prefixed with the category:

    <Category>/<DLG ID or MISSING_<Character>_<Category>_n>
    <Word>/<Category without Word>/<DLG ID or MISSING_<Character>_<Category>_n>

The second form applies when the category contains a "folder word" (any
capitalization) from the machine-wide list in Configure Spreadsheet -- by
default a list of action words (see DEFAULT_FOLDER_WORDS). If several listed
words appear, the first one in the list wins.

Regions already in the project are respected, so running the tool again (or on
more items later) never repeats a name:

- A DLG ID that already ends a region's name (DLG IDs are unique) is skipped;
  the items take the next unused IDs.
- The MISSING number continues after the highest one already used with the
  same prefix, Character and Category.
- An item already covered by a region with the same prefix is skipped: it
  doesn't get a second region.

"Pre-existing" (entered in the dialog, remembered per Character+Category) is for
files made outside this session: the first N DLG IDs in sheet order count as
done and are skipped too, whether or not they're in the session. It only
affects DLG IDs, never MISSING numbers.
"""

import logging
import re
from dataclasses import dataclass, field

logger = logging.getLogger("tnm_vofx.region_tool.reaper_actions")

_SEPARATOR = r"[_\-\s]"
# Default folder words, in priority order (first match wins). Longer words come
# before words they contain ("JumpLand" before "Jump") so the longer one is found.
DEFAULT_FOLDER_WORDS = (
    "BodyFall",
    "Build",
    "BulletHitReact",
    "GenericEffort",
    "Grapple",
    "JumpLand",
    "Jump",
    "Mantle",
    "MeleeAttackExit",
    "MeleeAttack",
    "MeleeHitReact",
    "PushLift",
    "Throw",
    "KillStealth",
    "Death",
    "Stabbed",
    "Flesh",
    "Armor",
    "ExtraLight",
    "Light",
    "Medium",
    "Heavy",
    "Exhales",
    "Exit",
)


# Region edges round-trip through Reaper as doubles; treat edges this close as equal.
_EDGE_TOLERANCE = 0.001


@dataclass
class RegionAssignment:
    item: object
    name: str


@dataclass(frozen=True)
class ExistingRegion:
    start: float
    end: float
    name: str

    @property
    def folder(self) -> str:
        """Everything before the last "/", lowercased: "Mantle/HeavyExit/DLG_1" -> "mantle/heavyexit"."""
        return self.name.rpartition("/")[0].strip().lower()

    @property
    def tail(self) -> str:
        """The last part of the name, lowercased: the DLG ID or MISSING_<Character>_<Category>_n."""
        return self.name.rpartition("/")[2].strip().lower()


def _read_markers_and_regions(project) -> list[tuple[bool, float, float, str]]:
    """Every marker and region in the live project as (is_region, start, end, name), read in one batch."""
    import reapy
    from reapy import reascript_api as RPR

    entries = []
    with reapy.inside_reaper():
        for index in range(project.n_regions + project.n_markers):
            # (retval, proj, idx, isrgn, pos, rgnend, name, number)
            info = RPR.EnumProjectMarkers2(project.id, index, 0, 0, 0, 0, 0)
            name = info[6].decode("utf-8", "replace") if isinstance(info[6], bytes) else str(info[6] or "")
            entries.append((bool(info[3]), float(info[4]), float(info[5]), name))
    return entries


def read_existing_regions(project) -> list[ExistingRegion]:
    """All regions in the live project (start, end, name), read in one batch."""
    return [
        ExistingRegion(start, end, name)
        for is_region, start, end, name in _read_markers_and_regions(project)
        if is_region
    ]


def rename_regions(project, renames: dict[str, str]) -> int:
    """Rename every region called a key of `renames` to its value, as one undo step. Returns how many."""
    import reapy
    from reapy import reascript_api as RPR

    renamed = 0
    with reapy.inside_reaper():
        RPR.Undo_BeginBlock2(project.id)
        try:
            for index in range(project.n_regions + project.n_markers):
                # (retval, proj, idx, isrgn, pos, rgnend, name, number, color)
                info = RPR.EnumProjectMarkers3(project.id, index, 0, 0, 0, 0, 0, 0)
                name = info[6].decode("utf-8", "replace") if isinstance(info[6], bytes) else str(info[6] or "")
                new_name = renames.get(name)
                if info[3] and new_name and new_name != name:
                    RPR.SetProjectMarkerByIndex2(project.id, index, True, info[4], info[5], info[7], new_name, info[8], 0)
                    renamed += 1
                    logger.info("Renamed region %r -> %r", name, new_name)
        finally:
            RPR.Undo_EndBlock2(project.id, "Rename breathing regions", -1)
    return renamed


def read_markers(project) -> list[tuple[float, str]]:
    """All markers (not regions) in the live project as (position, name)."""
    return [(start, name) for is_region, start, _end, name in _read_markers_and_regions(project) if not is_region]


def closest_marker_before(position: float, markers: list[tuple[float, str]]) -> str | None:
    """Name of the last marker at or before `position` (None if there isn't one).

    A marker sitting exactly on the position counts. Markers with blank names are ignored.
    """
    eligible = [(pos, name) for pos, name in markers if pos <= position + _EDGE_TOLERANCE and name.strip()]
    if not eligible:
        return None
    return max(eligible, key=lambda marker: marker[0])[1]


def first_selected_item_position(project) -> float | None:
    """Start of the earliest unmuted selected item (None if nothing unmuted is selected)."""
    items = get_unmuted_selected_items_sorted(project)
    return items[0].position if items else None


def marker_before_selection(project) -> str | None:
    """Name of the closest marker at or before the first unmuted selected item (None if none)."""
    position = first_selected_item_position(project)
    if position is None:
        return None
    return closest_marker_before(position, read_markers(project))


def suggest_from_marker(marker: str | None, candidates: list[str], aliases: dict[str, str] | None = None) -> str:
    """The top fuzzy match for the marker's name among candidates ('' if none is close enough).

    aliases: extra names that find a candidate (see fuzzy.best_matches).
    """
    from tnm_vofx.region_tool.fuzzy import SUGGESTION_THRESHOLD, best_matches

    if not marker:
        return ""
    matches = best_matches(marker, candidates, limit=1, threshold=SUGGESTION_THRESHOLD, aliases=aliases)
    return matches[0] if matches else ""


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


def missing_stem(character: str, category: str) -> str:
    """The start of a MISSING name, before its number: "MISSING_<Character>_<Category>"."""
    return f"MISSING_{character.strip()}_{category.strip()}"


def region_names(
    character: str,
    category: str,
    dlgids: list[str],
    count: int,
    folder_words=DEFAULT_FOLDER_WORDS,
    first_missing: int = 1,
) -> list[str]:
    """Names for `count` regions: DLG IDs while they last, then MISSING_<Character>_<Category>_<first_missing>, ..."""
    prefix = category_prefix(category, folder_words)
    stem = missing_stem(character, category)
    names = []
    for index in range(count):
        tail = dlgids[index] if index < len(dlgids) else f"{stem}_{index - len(dlgids) + first_missing}"
        names.append(f"{prefix}/{tail}")
    return names


def ids_already_used(dlgids: list[str], existing: list[ExistingRegion]) -> list[str]:
    """The DLG IDs that already end a region's name (any capitalization), in sheet order."""
    used = {region.tail for region in existing}
    return [dlgid for dlgid in dlgids if dlgid.strip().lower() in used]


def next_missing_number(prefix: str, stem: str, existing: list[ExistingRegion]) -> int:
    """1 + the highest <stem>_n already used under this prefix (1 if none)."""
    folder = prefix.strip().lower()
    pattern = re.compile(rf"{re.escape(stem.strip().lower())}_(\d+)")
    numbers = [
        int(match.group(1))
        for region in existing
        if region.folder == folder and (match := pattern.fullmatch(region.tail))
    ]
    return max(numbers, default=0) + 1


def is_already_named(item, prefix: str, existing: list[ExistingRegion]) -> bool:
    """True if a region with this prefix already covers the whole item."""
    folder = prefix.strip().lower()
    start, end = item.position, item.position + item.length
    return any(
        region.folder == folder and region.start <= start + _EDGE_TOLERANCE and region.end >= end - _EDGE_TOLERANCE
        for region in existing
    )


def get_unmuted_selected_items_sorted(project) -> list:
    """Selected items, unmuted only, sorted chronologically (ties broken by track order)."""
    items = [item for item in project.selected_items if not item.get_info_value("B_MUTE")]

    def sort_key(item):
        track = item.track
        track_index = track.index if track.index is not None else -1
        return (item.position, track_index)

    return sorted(items, key=sort_key)


def assign_names(
    items: list, character: str, category: str, dlgids: list[str], folder_words=DEFAULT_FOLDER_WORDS
) -> list[RegionAssignment]:
    """One assignment per item, in the given (chronological) order."""
    names = region_names(character, category, dlgids, len(items), folder_words)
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
    missing: int  # regions named MISSING_<Character>_<Category>_n
    unused_dlgids: int  # DLG IDs left over (more IDs than items)
    selected: int = 0  # unmuted selected items
    already_named_items: int = 0  # items skipped: a region with this prefix already covers them
    ids_in_session: list[str] = field(default_factory=list)  # DLG IDs skipped: already a region's name
    first_missing: int = 1  # number of the first new MISSING name
    ids_pre_existing: list[str] = field(default_factory=list)  # DLG IDs skipped: the first N, made outside the session


def run_region_naming(
    project,
    character: str,
    category: str,
    dlgids_in_spreadsheet_order: list[str],
    folder_words=DEFAULT_FOLDER_WORDS,
    existing_regions: list[ExistingRegion] | None = None,
    pre_existing: int = 0,
) -> NamingResult:
    """Full pipeline: selected unmuted items -> chronological -> named -> regions.

    existing_regions defaults to the project's own regions (read from Reaper).
    pre_existing: how many DLG IDs, from the top of the sheet order, were already
    made outside this session and are skipped (see the module docstring).
    """
    if existing_regions is None:
        existing_regions = read_existing_regions(project)
    prefix = category_prefix(category, folder_words)
    pre_existing = max(0, pre_existing)
    ids_pre_existing = dlgids_in_spreadsheet_order[:pre_existing]
    remaining = dlgids_in_spreadsheet_order[pre_existing:]

    selected = get_unmuted_selected_items_sorted(project)
    items = [item for item in selected if not is_already_named(item, prefix, existing_regions)]
    in_session = ids_already_used(remaining, existing_regions)
    in_session_keys = {dlgid.strip().lower() for dlgid in in_session}
    available = [dlgid for dlgid in remaining if dlgid.strip().lower() not in in_session_keys]
    first_missing = next_missing_number(prefix, missing_stem(character, category), existing_regions)

    names = region_names(character, category, available, len(items), folder_words, first_missing)
    regions = create_regions(project, [RegionAssignment(item, name) for item, name in zip(items, names)])
    named = min(len(items), len(available))
    return NamingResult(
        regions=regions,
        named_from_sheet=named,
        missing=len(items) - named,
        unused_dlgids=len(available) - named,
        selected=len(selected),
        already_named_items=len(selected) - len(items),
        ids_in_session=in_session,
        first_missing=first_missing,
        ids_pre_existing=ids_pre_existing,
    )
