"""One-time per-machine Reaper-side setup, shared by the CLI script and the tray menu.

Two things need to happen once per machine, with Reaper able to pick up config
file changes on its next launch:
1. reapy's own bridge gets configured (reapy.configure_reaper()).
2. Our Lua trigger script gets registered as a Reaper action, so the user
   doesn't have to manually do Actions > Load ReaScript... themselves.

reapy ships its own `add_reascript` for step 2, but it's hardcoded to reject
anything that isn't a .py file (raises ValueError) -- it was written only for
reapy's own Python bridge script. Lua ReaScripts are registered in reaper-kb.ini
via the exact same mechanism, so this module duplicates that handful of lines
without the extension restriction, rather than depending on an API that would
refuse our file outright.
"""

from __future__ import annotations

import random
import re
import shutil
import string
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
TRIGGER_LUA_SCRIPT = REPO_ROOT / "reaper_scripts" / "tnm_trigger_region_tool.lua"


def _new_reascript_code(existing_content: str) -> str:
    chars = string.ascii_letters + string.digits
    while True:
        code = "RS" + "".join(random.choice(chars) for _ in range(40))
        if code not in existing_content:
            return code


def register_lua_action(resource_path: str | Path, script_path: str | Path) -> str:
    """Add a Lua ReaScript to Reaper's Actions list by editing reaper-kb.ini.

    Idempotent: if script_path is already registered, returns its existing
    action id instead of adding a duplicate entry (same behavior as reapy's
    own add_reascript).

    Parameters
    ----------
    resource_path : Reaper resource directory (see reapy.config.resource_path).
    script_path : Path to the .lua (or any ReaScript) file to register.

    Returns
    -------
    str
        The action command id, e.g. '"_RS...'" -- usable as an action ID.
    """
    script_path = Path(script_path).resolve()
    if not script_path.is_file():
        raise FileNotFoundError(script_path)

    ini_file = Path(resource_path) / "reaper-kb.ini"
    ini_file.touch(exist_ok=True)
    content = ini_file.read_text(encoding="utf-8")

    for line in re.findall(r"^SCR 4 0 .*", content, re.MULTILINE):
        if line.split(" ")[-1] == str(script_path):
            return '"_{}"'.format(line.split(" ")[3].strip('_'))

    # Mirror reapy's own Config class: back up the pristine, never-touched-by-us
    # state once, and the immediate pre-write state every time, before editing.
    before_backup = ini_file.with_name(ini_file.name + ".before-tnm-vofx.bak")
    if not before_backup.exists():
        shutil.copy(ini_file, before_backup)
    shutil.copy(ini_file, ini_file.with_name(ini_file.name + ".bak"))

    code = _new_reascript_code(content)
    new_line = f'SCR 4 0 {code} "Custom: {script_path.name}" {script_path}'
    with ini_file.open("a", encoding="utf-8") as f:
        if content and not content.endswith("\n"):
            f.write("\n")
        f.write(new_line + "\n")

    return f'"_{code}"'
