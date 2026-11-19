"""Per-project settings, persisted into the Reaper project itself via ExtState.

ExtState written through SetProjExtState is saved inside the .rpp file on project
save, so the spreadsheet path/column mapping/last-used Character travels with the
project on copy, rename, or version control with zero extra bookkeeping -- unlike
a sidecar file, which would need to track project renames/moves itself.

Category is intentionally NOT persisted: it always starts blank in the dialog,
per product decision.
"""

import json
from dataclasses import asdict, dataclass

EXT_STATE_SECTION = "tnm_vofx"
EXT_STATE_KEY = "settings_json"


@dataclass
class ProjectSettings:
    spreadsheet_path: str = ""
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
