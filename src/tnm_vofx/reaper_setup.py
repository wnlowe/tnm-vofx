"""One-time per-machine Reaper-side setup, shared by the CLI script and the tray menu.

Two things need to happen once per machine, with Reaper able to pick up config
file changes on its next launch:
1. reapy's bridge gets configured: Python enabled in Reaper and pointed at a
   real libpython, reapy's web interface added, and reapy's
   activate_reapy_server.py registered as an action.
2. Our Lua trigger script gets registered as a Reaper action, so the user
   doesn't have to manually do Actions > Load ReaScript... themselves.

Where the Python for step 1 comes from depends on how the app is running:
- From source (uv): the Python running this code -- the same thing
  reapy.configure_reaper() would do.
- Frozen (PyInstaller .app): the bundled Python can't be used by Reaper (its
  stdlib lives inside PyInstaller's archive, and the .app's own path may be a
  randomized read-only App Translocation path). So the build ships a standalone
  Python runtime with reapy pre-installed as a tarball, and setup extracts it
  to a stable folder in the app-data directory and points Reaper at that.

reapy ships its own `add_reascript`, but it's hardcoded to reject anything that
isn't a .py file (raises ValueError) -- it was written only for reapy's own
Python bridge script. Lua ReaScripts are registered in reaper-kb.ini via the
exact same mechanism, so this module duplicates that handful of lines without
the extension restriction, and uses it for both scripts.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
import shutil
import string
import sys
import tarfile
from dataclasses import dataclass
from pathlib import Path

from tnm_vofx.config.paths import app_data_dir

IS_FROZEN = getattr(sys, "frozen", False)

# Source checkout: repo root. Frozen: PyInstaller's bundle dir, where the build
# puts reaper_scripts/ and the runtime tarball via --add-data.
BUNDLE_ROOT = Path(sys._MEIPASS) if IS_FROZEN else Path(__file__).resolve().parent.parent.parent  # type: ignore[attr-defined]
TRIGGER_LUA_SCRIPT = BUNDLE_ROOT / "reaper_scripts" / "tnm_trigger_region_tool.lua"
BUNDLED_RUNTIME_TARBALL = BUNDLE_ROOT / "reaper_python" / "reaper-python.tar.gz"

# Top-level folder name inside the tarball (set by the build workflow).
RUNTIME_DIRNAME = "reaper-python"
_RUNTIME_MARKER = ".tnm-vofx-runtime.json"


class ReaperSetupError(RuntimeError):
    """A setup problem the user can act on; the message is shown to them as-is."""


@dataclass(frozen=True)
class PythonRuntime:
    shared_library: Path  # libpython .dylib/.dll/.so Reaper should load
    activate_script: Path  # reapy's activate_reapy_server.py, importable by that Python


@dataclass(frozen=True)
class SetupResult:
    resource_path: Path
    python_library: Path
    trigger_action_id: str


def default_resource_path() -> Path | None:
    """Reaper's standard (non-portable) resource folder, if Reaper has been run on this machine."""
    from reapy.config.resource_path import get_resource_path

    path = get_resource_path(detect_portable_install=False)
    return Path(path) if path else None


def is_reaper_running() -> bool:
    import psutil

    for proc in psutil.process_iter(["name"]):
        name = (proc.info.get("name") or "").lower()
        if name in ("reaper", "reaper.exe"):
            return True
    return False


def _new_reascript_code(existing_content: str) -> str:
    chars = string.ascii_letters + string.digits
    while True:
        code = "RS" + "".join(random.choice(chars) for _ in range(40))
        if code not in existing_content:
            return code


def register_lua_action(resource_path: str | Path, script_path: str | Path) -> str:
    """Add a ReaScript (Lua or Python) to Reaper's Actions list by editing reaper-kb.ini.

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


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def install_bundled_runtime(tarball: Path, dest_parent: Path) -> PythonRuntime:
    """Extract the bundled Python runtime to dest_parent/reaper-python (skipped if already current).

    Re-extracts whenever the tarball differs from the one last installed, so a
    newer app build replaces an older runtime.
    """
    if not tarball.is_file():
        raise ReaperSetupError(
            f"This build doesn't include the Python runtime Reaper needs ({tarball.name} is missing)."
        )
    runtime_dir = dest_parent / RUNTIME_DIRNAME
    marker = runtime_dir / _RUNTIME_MARKER
    tarball_hash = _sha256(tarball)

    current = None
    if marker.is_file():
        try:
            current = json.loads(marker.read_text(encoding="utf-8")).get("sha256")
        except (OSError, ValueError):
            current = None

    if current != tarball_hash:
        if runtime_dir.exists():
            shutil.rmtree(runtime_dir)
        dest_parent.mkdir(parents=True, exist_ok=True)
        with tarfile.open(tarball, "r:gz") as tar:
            tar.extractall(dest_parent, filter="tar")
        if not runtime_dir.is_dir():
            raise ReaperSetupError(f"Runtime archive didn't contain a top-level '{RUNTIME_DIRNAME}' folder.")
        marker.write_text(json.dumps({"sha256": tarball_hash}), encoding="utf-8")

    return _locate_runtime(runtime_dir)


def _locate_runtime(runtime_dir: Path) -> PythonRuntime:
    if sys.platform == "darwin":
        lib_patterns = ["lib/libpython3*.dylib"]
    elif sys.platform.startswith("win"):
        lib_patterns = ["python3[0-9]*.dll"]  # not the python3.dll stable-ABI stub
    else:
        lib_patterns = ["lib/libpython3*.so*"]
    libs = sorted(p for pattern in lib_patterns for p in runtime_dir.glob(pattern) if p.is_file())
    if not libs:
        raise ReaperSetupError(f"No Python shared library found in {runtime_dir}.")

    scripts = list(runtime_dir.glob("**/site-packages/reapy/reascripts/activate_reapy_server.py"))
    if not scripts:
        raise ReaperSetupError(f"reapy isn't installed in the bundled runtime at {runtime_dir}.")

    return PythonRuntime(shared_library=libs[0], activate_script=scripts[0])


def current_python_runtime() -> PythonRuntime:
    """The Python Reaper should load: the bundled runtime when frozen, else the running interpreter."""
    if IS_FROZEN:
        return install_bundled_runtime(BUNDLED_RUNTIME_TARBALL, app_data_dir())

    from reapy.config import get_python_shared_library
    from reapy.config.config import get_activate_reapy_server_path

    return PythonRuntime(
        shared_library=Path(get_python_shared_library()),
        activate_script=Path(get_activate_reapy_server_path()),
    )


def _install_trigger_script(resource_path: Path) -> Path:
    """Path of the Lua trigger to register.

    From source, the repo copy is registered in place (edits take effect
    immediately). Frozen, it's copied into Reaper's own Scripts folder, since
    the .app may move or run from a translocated path.
    """
    if not TRIGGER_LUA_SCRIPT.is_file():
        raise ReaperSetupError(f"Trigger script missing from this build: {TRIGGER_LUA_SCRIPT}")
    if not IS_FROZEN:
        return TRIGGER_LUA_SCRIPT
    dest_dir = resource_path / "Scripts" / "tnm-vofx"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / TRIGGER_LUA_SCRIPT.name
    shutil.copy2(TRIGGER_LUA_SCRIPT, dest)
    return dest


def configure_reaper(resource_path: str | Path, runtime: PythonRuntime | None = None) -> SetupResult:
    """Do the whole one-time setup against a Reaper resource folder. Safe to re-run.

    Reaper should be closed: it rewrites reaper.ini on exit, which would undo
    these edits.
    """
    from reapy.config.config import Config, add_web_interface, set_ext_state

    resource_path = Path(resource_path)
    if not (resource_path / "reaper.ini").is_file():
        raise ReaperSetupError(
            f"{resource_path} doesn't look like a Reaper resource folder (no reaper.ini). "
            "Launch Reaper once first, or choose the right folder."
        )
    runtime = runtime or current_python_runtime()

    # Same edits as reapy.config.enable_python, but with our chosen library
    # rather than whatever Python happens to be running this code.
    config = Config(str(resource_path / "reaper.ini"))
    config["reaper"]["reascript"] = "1"
    config["reaper"]["pythonlibpath64"] = str(runtime.shared_library.parent)
    config["reaper"]["pythonlibdll64"] = runtime.shared_library.name
    config.write()

    add_web_interface(str(resource_path))
    reapy_action = register_lua_action(resource_path, runtime.activate_script)
    set_ext_state("reapy", "activate_reapy_server", reapy_action, str(resource_path))

    trigger_action = register_lua_action(resource_path, _install_trigger_script(resource_path))
    return SetupResult(resource_path, runtime.shared_library, trigger_action)
