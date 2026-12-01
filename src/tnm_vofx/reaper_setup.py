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
import os
import random
import re
import shutil
import string
import sys
import tarfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from tnm_vofx.config.paths import app_data_dir

IS_FROZEN = getattr(sys, "frozen", False)

# Source checkout: repo root. Frozen: PyInstaller's bundle dir, where the build
# puts reaper_scripts/ and the runtime tarball via --add-data.
BUNDLE_ROOT = Path(sys._MEIPASS) if IS_FROZEN else Path(__file__).resolve().parent.parent.parent  # type: ignore[attr-defined]
TRIGGER_SCRIPTS_DIR = BUNDLE_ROOT / "reaper_scripts"
# Loaded by every action script from its own folder; not an action itself.
TRIGGER_COMMON_SCRIPT = TRIGGER_SCRIPTS_DIR / "tnm_trigger_common.lua"
# The Reaper actions tnm-vofx adds: label -> Lua script.
TRIGGER_ACTION_SCRIPTS = {
    "Name Regions": TRIGGER_SCRIPTS_DIR / "tnm_trigger_region_tool.lua",
    "Breathing": TRIGGER_SCRIPTS_DIR / "tnm_trigger_breathing_tool.lua",
}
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
    trigger_action_ids: dict[str, str]  # label (see TRIGGER_ACTION_SCRIPTS) -> Reaper action id

    @property
    def trigger_action_id(self) -> str:
        """The Name Regions action's id."""
        return self.trigger_action_ids["Name Regions"]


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


# reaper-kb.ini script line: SCR <flags> <section> <code> <description> <path>.
# Reaper tokenizes on whitespace with "..." quoting, so a path containing spaces
# (anything under macOS's ~/Library/Application Support) must be quoted, or
# Reaper reads only up to the first space and silently drops the action.
_SCR_LINE = re.compile(r'^SCR (\d+) (\d+) (\S+) ("[^"]*"|\S+) (.+?)\s*$')


def _scripts_dir(resource_path: str | Path) -> Path:
    return (Path(resource_path) / "Scripts").resolve()


def _kb_path_token(resource_path: str | Path, script_path: Path) -> str:
    """How script_path should appear in reaper-kb.ini: relative to Scripts/ if
    inside it (as Reaper itself writes it), quoted if it contains whitespace."""
    try:
        text = str(script_path.relative_to(_scripts_dir(resource_path)))
    except ValueError:
        text = str(script_path)
    return f'"{text}"' if re.search(r"\s", text) else text


def _kb_line_path(resource_path: str | Path, raw: str) -> Path:
    """Resolve the path part of an SCR line. Also accepts our own older,
    unquoted entries (the raw remainder of the line is the whole path)."""
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'`":
        raw = raw[1:-1]
    path = Path(raw)
    if not path.is_absolute():
        path = _scripts_dir(resource_path) / path
    return path


def _usable_file(path: Path) -> bool:
    """Whether path is a file this account can see.

    Paths in reaper-kb.ini may come from another machine or user account (copied
    Reaper settings). Under another account's home folder, is_file() raises
    PermissionError instead of returning False; treat that as missing too.
    """
    try:
        return path.is_file()
    except OSError:
        return False


def _same_path(a: Path, b: Path) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _same_name(a: Path, b: Path) -> bool:
    return os.path.normcase(a.name) == os.path.normcase(b.name)


def find_registered_action(resource_path: str | Path, script_path: str | Path) -> str | None:
    """Action id of script_path in reaper-kb.ini, or None if it isn't registered."""
    ini_file = Path(resource_path) / "reaper-kb.ini"
    if not ini_file.is_file():
        return None
    script_path = Path(script_path).resolve()
    for line in ini_file.read_text(encoding="utf-8", errors="replace").splitlines():
        m = _SCR_LINE.match(line)
        if m and _same_path(_kb_line_path(resource_path, m.group(5)), script_path):
            return f'"_{m.group(3).lstrip("_")}"'
    return None


def register_lua_action(resource_path: str | Path, script_path: str | Path) -> str:
    """Add a ReaScript (Lua or Python) to Reaper's Actions list by editing reaper-kb.ini.

    Idempotent: if script_path is already registered, returns its existing
    action id instead of adding a duplicate entry. An existing entry in a format
    Reaper can't read (an unquoted path with spaces, as earlier versions of this
    function wrote) is rewritten in place, keeping its action id so any
    shortcut bound to it survives.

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
    lines = content.splitlines()
    path_token = _kb_path_token(resource_path, script_path)

    def line_for(flags: str, section: str, code: str, description: str) -> str:
        return f"SCR {flags} {section} {code} {description} {path_token}"

    exact_code = None
    repointed_code = None
    changed = False
    for i, line in enumerate(lines):
        m = _SCR_LINE.match(line)
        if not m:
            continue
        line_path = _kb_line_path(resource_path, m.group(5))
        if _same_path(line_path, script_path):
            exact_code = exact_code or m.group(3)
        elif _same_name(line_path, script_path) and not _usable_file(line_path):
            # The same script at a path that no longer exists: Reaper settings
            # copied from another machine or user account, or an old install
            # location. Point it here, keeping its action id, so shortcuts bound
            # to it and any stale id elsewhere (e.g. ext state) run this copy.
            repointed_code = repointed_code or m.group(3)
        else:
            continue
        if m.group(5) != path_token:
            lines[i] = line_for(m.group(1), m.group(2), m.group(3), m.group(4))
            changed = True

    if changed:
        _backup_kb_ini(ini_file)
        ini_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    code = exact_code or repointed_code
    if code:
        return f'"_{code.lstrip("_")}"'

    _backup_kb_ini(ini_file)
    code = _new_reascript_code(content)
    with ini_file.open("a", encoding="utf-8") as f:
        if content and not content.endswith("\n"):
            f.write("\n")
        f.write(line_for("4", "0", code, f'"Custom: {script_path.name}"') + "\n")

    return f'"_{code}"'


def _backup_kb_ini(ini_file: Path) -> None:
    # Mirror reapy's own Config class: back up the pristine, never-touched-by-us
    # state once, and the immediate pre-write state every time, before editing.
    before_backup = ini_file.with_name(ini_file.name + ".before-tnm-vofx.bak")
    if not before_backup.exists():
        shutil.copy(ini_file, before_backup)
    shutil.copy(ini_file, ini_file.with_name(ini_file.name + ".bak"))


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

    patch_bundled_reapy(runtime_dir)  # every time: also fixes runtimes installed by older versions
    return _locate_runtime(runtime_dir)


# reapy's bridge server binds every network interface and executes any
# module.function a client names, unauthenticated -- i.e. anyone on the
# network could run code on this machine while Reaper is open. The app only
# ever connects from the same machine, so the bundled copy is patched to
# listen on loopback only.
_BRIDGE_BIND_ANY = 'self.bind(("0.0.0.0", port))'
_BRIDGE_BIND_LOCAL = 'self.bind(("127.0.0.1", port))'


def _bridge_server_file(runtime_dir: Path) -> Path | None:
    return next(iter(runtime_dir.glob("**/site-packages/reapy/tools/network/server.py")), None)


def make_bridge_local_only(runtime_dir: Path) -> None:
    """Patch the bundled reapy bridge to accept connections from this computer only. Idempotent."""
    server_file = _bridge_server_file(runtime_dir)
    if server_file is None:
        raise ReaperSetupError(f"reapy's bridge server isn't in the bundled runtime at {runtime_dir}.")
    text = server_file.read_text(encoding="utf-8")
    if _BRIDGE_BIND_LOCAL in text:
        return
    if _BRIDGE_BIND_ANY not in text:
        raise ReaperSetupError(
            f"Couldn't make reapy's bridge local-only: {server_file} doesn't contain the expected code."
        )
    server_file.write_text(text.replace(_BRIDGE_BIND_ANY, _BRIDGE_BIND_LOCAL), encoding="utf-8")


# reapy's bridge always uses port 2306. If something else on this computer
# already holds it, the bridge can't start. Patched to use 2306 when it's free
# on this computer, else any free port; reapy already publishes the port it
# uses in Reaper's ext state, which is where the app reads it from.
_BRIDGE_PORT_FIXED = '''def get_new_reapy_server():
    server_port = reapy.config.REAPY_SERVER_PORT
'''
_BRIDGE_PORT_DYNAMIC = '''def _tnm_vofx_free_port(preferred):
    # Added by tnm-vofx: the preferred port if it's free on this computer, else any free one.
    import socket

    for port in (preferred, 0):
        probe = socket.socket()
        try:
            probe.bind(("127.0.0.1", port))
            return probe.getsockname()[1]
        except OSError:
            continue
        finally:
            probe.close()
    return preferred


def get_new_reapy_server():
    server_port = _tnm_vofx_free_port(reapy.config.REAPY_SERVER_PORT)
'''


def make_bridge_port_dynamic(runtime_dir: Path) -> None:
    """Patch the bundled reapy bridge to pick a free port on this computer. Idempotent."""
    script = next(iter(runtime_dir.glob("**/site-packages/reapy/reascripts/activate_reapy_server.py")), None)
    if script is None:
        raise ReaperSetupError(f"reapy's bridge script isn't in the bundled runtime at {runtime_dir}.")
    text = script.read_text(encoding="utf-8")
    if "_tnm_vofx_free_port" in text:
        return
    if _BRIDGE_PORT_FIXED not in text:
        raise ReaperSetupError(
            f"Couldn't make reapy's bridge port dynamic: {script} doesn't contain the expected code."
        )
    script.write_text(text.replace(_BRIDGE_PORT_FIXED, _BRIDGE_PORT_DYNAMIC), encoding="utf-8")


def patch_bundled_reapy(runtime_dir: Path) -> None:
    """All changes the app makes to its bundled reapy: local-only bridge, free port."""
    make_bridge_local_only(runtime_dir)
    make_bridge_port_dynamic(runtime_dir)


def bridge_is_local_only(activate_script: Path) -> bool | None:
    """Whether the reapy install that owns this activate script listens on loopback only (None: can't tell)."""
    reapy_dir = activate_script.resolve().parent.parent  # .../reapy/reascripts/activate_reapy_server.py
    server_file = reapy_dir / "tools" / "network" / "server.py"
    if not server_file.is_file():
        return None
    text = server_file.read_text(encoding="utf-8", errors="replace")
    if _BRIDGE_BIND_LOCAL in text:
        return True
    return False if _BRIDGE_BIND_ANY in text else None


def secure_installed_runtime() -> None:
    """At app startup: patch an already-installed bundled runtime (from an older app version) in place,
    so users don't have to re-run setup. Takes effect the next time Reaper starts."""
    runtime_dir = app_data_dir() / RUNTIME_DIRNAME
    if IS_FROZEN and runtime_dir.is_dir():
        patch_bundled_reapy(runtime_dir)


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


def _install_trigger_scripts(resource_path: Path) -> dict[str, Path]:
    """The Lua action scripts to register (label -> path), with the shared helper beside them.

    From source, the repo copies are registered in place (edits take effect
    immediately). Frozen, they're copied into Reaper's own Scripts folder, since
    the app may move or run from a translocated path.
    """
    for script in (TRIGGER_COMMON_SCRIPT, *TRIGGER_ACTION_SCRIPTS.values()):
        if not script.is_file():
            raise ReaperSetupError(f"Trigger script missing from this build: {script}")
    if not IS_FROZEN:
        return dict(TRIGGER_ACTION_SCRIPTS)
    dest_dir = resource_path / "Scripts" / "tnm-vofx"
    dest_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(TRIGGER_COMMON_SCRIPT, dest_dir / TRIGGER_COMMON_SCRIPT.name)
    installed = {}
    for label, script in TRIGGER_ACTION_SCRIPTS.items():
        installed[label] = dest_dir / script.name
        shutil.copy2(script, installed[label])
    return installed


def configure_reaper(
    resource_path: str | Path,
    runtime: PythonRuntime | None = None,
    progress: Callable[[str], None] | None = None,
) -> SetupResult:
    """Do the whole one-time setup against a Reaper resource folder. Safe to re-run.

    Reaper should be closed: it rewrites reaper.ini on exit, which would undo
    these edits. `progress` receives a line of text per completed step.
    """
    from reapy.config.config import Config, add_web_interface, set_ext_state

    report = progress or (lambda _msg: None)
    resource_path = Path(resource_path)
    if not (resource_path / "reaper.ini").is_file():
        raise ReaperSetupError(
            f"{resource_path} doesn't look like a Reaper resource folder (no reaper.ini). "
            "Launch Reaper once first, or choose the right folder."
        )
    if runtime is None:
        if IS_FROZEN:
            report("Installing the Python runtime for Reaper (first time takes a few seconds)...")
        runtime = current_python_runtime()
    report(f"Python for Reaper: {runtime.shared_library}")

    # Same edits as reapy.config.enable_python, but with our chosen library
    # rather than whatever Python happens to be running this code.
    config = Config(str(resource_path / "reaper.ini"))
    config["reaper"]["reascript"] = "1"
    config["reaper"]["pythonlibpath64"] = str(runtime.shared_library.parent)
    config["reaper"]["pythonlibdll64"] = runtime.shared_library.name
    config.write()
    report("Enabled Python in reaper.ini")

    add_web_interface(str(resource_path))
    report(f"Added reapy's web interface (port {REAPY_WEB_PORT})")

    reapy_action = register_lua_action(resource_path, runtime.activate_script)
    set_ext_state("reapy", "activate_reapy_server", reapy_action, str(resource_path))
    report(f"Registered reapy bridge action {reapy_action}: {runtime.activate_script}")

    action_ids = {}
    for label, script in _install_trigger_scripts(resource_path).items():
        action_ids[label] = register_lua_action(resource_path, script)
        report(f"Registered {label} action {action_ids[label]}: {script}")
    return SetupResult(resource_path, runtime.shared_library, action_ids)


REAPY_WEB_PORT = 2307  # reapy.config.WEB_INTERFACE_PORT


@dataclass(frozen=True)
class CheckItem:
    ok: bool | None  # None = not applicable yet (e.g. Reaper isn't running)
    label: str
    detail: str = ""


def _registered_script(resource_path: Path, filename: str) -> Path | None:
    """Path of the registered script with this filename in reaper-kb.ini, if any.

    Prefers an entry whose file exists, so a leftover entry for a missing copy
    doesn't hide a working one.
    """
    ini_file = resource_path / "reaper-kb.ini"
    if not ini_file.is_file():
        return None
    found = None
    for line in ini_file.read_text(encoding="utf-8", errors="replace").splitlines():
        m = _SCR_LINE.match(line)
        if m:
            path = _kb_line_path(resource_path, m.group(5))
            if path.name == filename:
                if _usable_file(path):
                    return path
                found = found or path
    return found


def check_setup(
    resource_path: str | Path, reaper_running: bool, connected: bool, connection_problem: str | None = None
) -> list[CheckItem]:
    """Read Reaper's config back and report what's in place, for the setup window."""
    from reapy.config.config import Config, web_interface_exists

    resource_path = Path(resource_path)
    items: list[CheckItem] = []
    ini = resource_path / "reaper.ini"
    if not ini.is_file():
        return [CheckItem(False, "Reaper settings folder", f"No reaper.ini in {resource_path}")]

    config = Config(str(ini))
    section = config["reaper"] if config.has_section("reaper") else {}
    lib = Path(section.get("pythonlibpath64", "")) / section.get("pythonlibdll64", "")
    python_ok = section.get("reascript") == "1" and _usable_file(lib)
    items.append(CheckItem(python_ok, "Python enabled in Reaper", str(lib) if python_ok else f"Library not found: {lib}"))
    items.append(CheckItem(web_interface_exists(str(resource_path), REAPY_WEB_PORT), "reapy web interface"))

    for label, filename in (
        ("reapy bridge action", "activate_reapy_server.py"),
        *((f"{name} action ({script.stem})", script.name) for name, script in TRIGGER_ACTION_SCRIPTS.items()),
    ):
        path = _registered_script(resource_path, filename)
        if path is None:
            items.append(CheckItem(False, label, "Not in reaper-kb.ini. Run Setup again."))
        elif not _usable_file(path):
            items.append(CheckItem(False, label, f"Registered, but the file is missing: {path}"))
        elif filename != "activate_reapy_server.py" and not _usable_file(path.parent / TRIGGER_COMMON_SCRIPT.name):
            items.append(CheckItem(False, label, f"{TRIGGER_COMMON_SCRIPT.name} is missing next to it. Run Setup again."))
        else:
            items.append(CheckItem(True, label, str(path)))
            if filename == "activate_reapy_server.py":
                local_only = bridge_is_local_only(path)
                detail = {
                    True: "",
                    False: "Reachable from other computers on the network. Run Setup again to fix.",
                    None: "Couldn't check this reapy copy",
                }[local_only]
                items.append(CheckItem(local_only, "reapy bridge only reachable from this computer", detail))

    items.append(CheckItem(reaper_running or None, "Reaper running", "" if reaper_running else "Start Reaper to finish"))
    items.append(
        CheckItem(connected if reaper_running else None, "tnm-vofx connected to Reaper",
                  "" if connected or not reaper_running else (connection_problem or "Reaper is running but reapy can't reach it"))
    )
    return items
