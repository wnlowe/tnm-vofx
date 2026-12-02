"""Per-project settings, persisted into the Reaper project itself via ExtState,
plus a per-machine fallback so the ingestion dialog doesn't start blank for
every new project.

ExtState written through SetProjExtState is saved inside the .rpp file on project
save, so the spreadsheet path/column mapping/last-used Character travels with the
project on copy, rename, or version control with zero extra bookkeeping -- unlike
a sidecar file, which would need to track project renames/moves itself.

Category is intentionally NOT persisted: it always starts blank in the dialog,
per product decision.

Most studios reuse the same spreadsheet and column layout across many Reaper
projects, so the ingestion dialog also remembers the last-used spreadsheet path
and column mapping in a per-machine app-data file (not per-project ExtState,
since a fresh project has no ExtState yet). Per-project settings, once saved,
always take priority over this machine-wide fallback -- it only pre-fills the
dialog before a project has its own settings. last_character is deliberately
excluded from the machine-wide copy: it's meaningfully per-project/per-character,
not a sensible global default.
"""

import json
from dataclasses import asdict, dataclass, replace

from tnm_vofx.config.paths import app_data_dir
from tnm_vofx.region_tool import reaper_actions

EXT_STATE_SECTION = "tnm_vofx"
EXT_STATE_KEY = "settings_json"
GLOBAL_SETTINGS_FILENAME = "last_spreadsheet_settings.json"
FOLDER_WORDS_FILENAME = "folder_words.json"
CATEGORY_MAPPINGS_FILENAME = "category_mappings.json"
DEFAULT_FOLDER_WORDS = list(reaper_actions.DEFAULT_FOLDER_WORDS)


@dataclass
class ProjectSettings:
    spreadsheet_path: str = ""
    sheet_name: str = ""  # workbook sheet to read; "" = first sheet (and always for CSV)
    character_col: str = ""
    category_col: str = ""
    dlgid_col: str = ""
    last_character: str = ""

    def is_configured(self) -> bool:
        return bool(self.spreadsheet_path and self.character_col and self.category_col and self.dlgid_col)


def load_project_settings(project) -> ProjectSettings:
    raw = project.get_ext_state(EXT_STATE_SECTION, EXT_STATE_KEY)
    if not raw:
        return ProjectSettings()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return ProjectSettings()
    return ProjectSettings(**{**asdict(ProjectSettings()), **data})


def save_project_settings(project, settings: ProjectSettings) -> None:
    project.set_ext_state(EXT_STATE_SECTION, EXT_STATE_KEY, json.dumps(asdict(settings)))


# Pre-existing counts: how many files for a Character+Category (Name Regions) or
# breathing category+character were made outside this session. Saved in the
# project, one JSON object keyed by pre_existing_key(); 0 isn't stored.

PRE_EXISTING_KEY = "pre_existing_json"
PRE_EXISTING_REGIONS = "regions"
PRE_EXISTING_BREATHING = "breathing"


def pre_existing_key(scope: str, character: str, category: str) -> str:
    """Key for one count, ignoring capitalization and surrounding spaces."""
    return "\t".join(part.strip().lower() for part in (scope, character, category))


def load_pre_existing(project) -> dict[str, int]:
    raw = project.get_ext_state(EXT_STATE_SECTION, PRE_EXISTING_KEY)
    try:
        data = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(key): int(value) for key, value in data.items() if isinstance(value, int) and value > 0}


def save_pre_existing(project, counts: dict[str, int]) -> None:
    data = {key: value for key, value in counts.items() if value > 0}
    project.set_ext_state(EXT_STATE_SECTION, PRE_EXISTING_KEY, json.dumps(data, sort_keys=True))


def remember_pre_existing(project, counts: dict[str, int], key: str, value: int) -> None:
    """Update one count in `counts` and save them all to the project."""
    if value > 0:
        counts[key] = value
    else:
        counts.pop(key, None)
    save_pre_existing(project, counts)


def _global_settings_path():
    return app_data_dir() / GLOBAL_SETTINGS_FILENAME


def load_global_settings() -> ProjectSettings:
    path = _global_settings_path()
    if not path.is_file():
        return ProjectSettings()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return ProjectSettings()
    return ProjectSettings(**{**asdict(ProjectSettings()), **data})


def save_global_settings(settings: ProjectSettings) -> None:
    # last_character is per-project/per-character, not a sensible machine-wide default.
    global_settings = replace(settings, last_character="")
    _global_settings_path().write_text(json.dumps(asdict(global_settings)), encoding="utf-8")


# Folder words (e.g. "Mantle"): a category containing one gets its own region
# folder level -- see reaper_actions.category_prefix. One machine-wide, ordered
# list (first match wins), edited in Configure Spreadsheet.


def clean_folder_words(words: list[str]) -> list[str]:
    """Trimmed, non-empty, no duplicates (ignoring case), no "/", order kept."""
    cleaned: list[str] = []
    for word in words:
        word = str(word).strip()
        if word and "/" not in word and word.lower() not in (w.lower() for w in cleaned):
            cleaned.append(word)
    return cleaned


def _folder_words_path():
    return app_data_dir() / FOLDER_WORDS_FILENAME


def load_folder_words() -> list[str]:
    path = _folder_words_path()
    if not path.is_file():
        return list(DEFAULT_FOLDER_WORDS)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return list(DEFAULT_FOLDER_WORDS)
    return clean_folder_words(data) if isinstance(data, list) else list(DEFAULT_FOLDER_WORDS)


def save_folder_words(words: list[str]) -> None:
    _folder_words_path().write_text(json.dumps(clean_folder_words(words)), encoding="utf-8")


# Category mappings: a marker name that means a differently named sheet
# category, e.g. marker "Grapple Light" = sheet "Grapple Normal". The marker
# name finds the sheet category in Name Regions; the DLG IDs always come from
# the sheet category; folder_from picks which of the two names builds the region
# folder and the MISSING name -- whether the category came from a marker or was
# picked by hand. One machine-wide list, edited in Configure Spreadsheet.

FOLDER_FROM_MARKER = "marker"
FOLDER_FROM_SHEET = "sheet"


@dataclass(frozen=True)
class CategoryMapping:
    marker: str
    sheet: str
    folder_from: str = FOLDER_FROM_MARKER

    @property
    def folder_name(self) -> str:
        """The name the region folder and MISSING name are built from."""
        return self.sheet if self.folder_from == FOLDER_FROM_SHEET else self.marker


# The list a machine starts with, until Configure Spreadsheet saves its own.
DEFAULT_CATEGORY_MAPPINGS = (CategoryMapping("Grapple Light", "Grapple Normal", FOLDER_FROM_MARKER),)


def clean_category_mappings(mappings) -> list[CategoryMapping]:
    """Trimmed; rows missing either name dropped; one row per sheet category (ignoring case), first kept."""
    cleaned: list[CategoryMapping] = []
    for mapping in mappings:
        if isinstance(mapping, dict):
            mapping = CategoryMapping(
                str(mapping.get("marker", "")),
                str(mapping.get("sheet", "")),
                str(mapping.get("folder_from", FOLDER_FROM_MARKER)),
            )
        marker, sheet = mapping.marker.strip(), mapping.sheet.strip()
        folder_from = FOLDER_FROM_SHEET if mapping.folder_from == FOLDER_FROM_SHEET else FOLDER_FROM_MARKER
        if marker and sheet and sheet.lower() not in (m.sheet.lower() for m in cleaned):
            cleaned.append(CategoryMapping(marker, sheet, folder_from))
    return cleaned


def marker_aliases(mappings: list[CategoryMapping]) -> dict[str, str]:
    """Marker name -> sheet category, for the Category field's search and the marker suggestion."""
    return {mapping.marker: mapping.sheet for mapping in mappings}


def mapping_for(category: str, mappings: list[CategoryMapping]) -> CategoryMapping | None:
    """The mapping whose sheet category is `category` (ignoring case), or None."""
    key = category.strip().lower()
    return next((mapping for mapping in mappings if mapping.sheet.lower() == key), None)


def naming_category(category: str, mappings: list[CategoryMapping]) -> str:
    """The name regions for this sheet category are built from (the category itself if it isn't mapped)."""
    mapping = mapping_for(category, mappings)
    return mapping.folder_name if mapping else category


def _category_mappings_path():
    return app_data_dir() / CATEGORY_MAPPINGS_FILENAME


def load_category_mappings() -> list[CategoryMapping]:
    path = _category_mappings_path()
    if not path.is_file():
        return list(DEFAULT_CATEGORY_MAPPINGS)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return list(DEFAULT_CATEGORY_MAPPINGS)
    return clean_category_mappings(data) if isinstance(data, list) else list(DEFAULT_CATEGORY_MAPPINGS)


def save_category_mappings(mappings: list[CategoryMapping]) -> None:
    data = [asdict(mapping) for mapping in clean_category_mappings(mappings)]
    _category_mappings_path().write_text(json.dumps(data), encoding="utf-8")


# Reading project data (ExtState) from a saved .rpp without opening it in Reaper,
# e.g. to import another project's Breathing categories. Reaper saves it as:
#
#   <EXTSTATE
#     <TNM_VOFX
#       SETTINGS_JSON '{"spreadsheet_path": ...}'
#     >
#   >
#
# Section and key are uppercased; a value with spaces or quotes is wrapped in
# whichever of " ' ` it doesn't contain.


def _rpp_value(text: str) -> str:
    """The first token of a .rpp line remainder, unquoted."""
    text = text.strip()
    if not text:
        return ""
    if text[0] in "\"'`":
        end = text.find(text[0], 1)
        return text[1:end] if end != -1 else text[1:]
    return text.split()[0]


def read_rpp_ext_state(path, section: str, key: str) -> str:
    """The project data value saved in a .rpp file under section/key ('' if there isn't one)."""
    from pathlib import Path

    text = Path(path).read_text(encoding="utf-8", errors="replace")
    section, key = section.upper(), key.upper()
    blocks: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("<"):
            blocks.append(stripped[1:].split(" ", 1)[0].upper())
        elif stripped == ">":
            if blocks:
                blocks.pop()
        elif len(blocks) == 3 and blocks[1] == "EXTSTATE" and blocks[2] == section:
            name, _, rest = stripped.partition(" ")
            if name.upper() == key:
                return _rpp_value(rest)
    return ""
