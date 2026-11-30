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
