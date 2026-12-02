"""Breathing regions: names for breaths, efforts and transitions.

Kept free of Qt imports so it's unit-testable without Reaper (see tests/test_breathing.py).

The names copy the reference set's rules (folder _DNE_TNM/Dev/BREATHING_REF), quirks
included, with these deliberate changes:
- the top folder is BREATHING (not BREATHING_REF);
- every heavily-injured file uses "Heavily_Injured" (the reference spells it four ways);
- the folder "Injured Transtions Heavy Medium" is spelled "Injured Transitions Heavy Medium";
- numbers are two digits (_01, not _001).

Region names are full paths, so rendering with $region rebuilds the folder tree:

    BREATHING/EFFORTS/HEAVY/Healthy Effort Heavy/vox_breath_default_effort_heavy_CROSS_in_01
    BREATHING/TRANSITIONS/Healthy Transition Heavy Medium/vox_breath_Normal_H2M_Inhale_CROSS_01A
    BREATHING/TRANSITIONS/Weak Transition Heavy Medium/vox_breath_weak_H2M_CROSS_in_01A

Breath and Effort numbers continue after the highest one already in the session
for the same category, character and direction (in and out count separately).
"Pre-existing" N (entered in the dialog, remembered per category and character)
says _01.._N were already made outside this session, for each direction: the
session's own regions are expected to be numbered after them, so a run starts
after the higher of the session's highest number and N + how many the session
has. Session numbers within 1..N overlap the outside files and are reported.
Transitions don't use it.
Transitions come in sets (01A, 01B, ... 02A, ...); a new run starts at the set
after the highest one already in the session for that category, character and
direction.

Xeno breathing (Type "Cross Xeno" or "Stealth Xeno" in the dialog) copies the
reference set _DNE_TNM/Match Files/BREATHING REF/XENO_BREATHING, folders included,
under its own top folder XENO_BREATHING. Inhales and exhales go in their own
subfolders:

    XENO_BREATHING/CROSS_XENO/Breathing/Heavy(Sprint)/Healthy/Inhale/vox_breath_default_heavy_XENO_CROSS_in_001
    XENO_BREATHING/STEALTH_XENO/Breathing/Idle/Exhales/VOX_BRTH_XENO_STEALTH_M_01_XL_Exhale_01
    XENO_BREATHING/CROSS_XENO/Breathing_TICS/Idle/VOX_XENO_CROSS_01_Mumble_Confused_01
    XENO_BREATHING/STEALTH_XENO/Breathing_TICs/Weeping (Plays when idle or Running)/VOX_XENO_STEALTH_M_01_Weeping_01

Cross Xeno breaths have three-digit numbers, as in the reference. Tics have no
in/out and are numbered like breaths (Pre-existing included), per tic type.
The character part is whatever the Character field holds, uppercased.
"""

import re
from dataclasses import dataclass, field

TOP_FOLDER = "BREATHING"
XENO_TOP_FOLDER = "XENO_BREATHING"

BREATH = "Breath"
EFFORT = "Effort"
TRANSITION = "Transition"
TIC = "Tic"
MODES = (BREATH, EFFORT, TRANSITION)  # Standard breathing (and what the category editor can add)

# Types in the dialog: each has its own modes and categories.
STANDARD = "Standard"
CROSS_XENO = "Cross Xeno"
STEALTH_XENO = "Stealth Xeno"
CREATURES = (STANDARD, CROSS_XENO, STEALTH_XENO)
_CREATURE_MODES = {STANDARD: MODES, CROSS_XENO: (BREATH, EFFORT, TIC), STEALTH_XENO: (BREATH, TIC)}

# How a category builds its file names (see BreathingCategory.stem).
STYLE_VOX_BREATH = "vox_breath"  # vox_breath_default_heavy_CROSS_in_01
STYLE_STEALTH = "stealth"  # VOX_BRTH_XENO_STEALTH_M_01_XL_Inhale_01
STYLE_TIC = "tic"  # VOX_XENO_CROSS_01_Mumble_Confused_01

IN = "in"
OUT = "out"

# Direction choices in the dialog.
ALL_IN = "all_in"
ALL_OUT = "all_out"
COMBO_IN_FIRST = "combo_in_first"
COMBO_OUT_FIRST = "combo_out_first"

HEALTH_STATES = ("Healthy", "Weak", "Injured", "Heavily Injured")

# Health word in file names. Breath/Effort and Transitions spell them differently in the reference.
_HEALTH_WORD = {"Healthy": "default", "Weak": "weak", "Injured": "injured", "Heavily Injured": "Heavily_Injured"}
_TRANSITION_HEALTH_WORD = {"Healthy": "Normal", "Weak": "weak", "Injured": "Injured", "Heavily Injured": "Heavily_Injured"}

# (intensity folder, category label in the folder name, label the dialog shows, file-name word)
_BREATH_INTENSITIES = (
    ("EXTRA_LIGHT", "Idle", "Extra Light", "xtra_light"),
    ("LIGHT", "Light", "Light", "light"),
    ("MEDIUM", "Jog", "Medium", "medium"),
    ("HEAVY", "Sprint", "Heavy", "heavy"),
)
# (folder, label, file-name word); "Heavily Injured" effort folders have no "Effort" in the reference.
_EFFORT_INTENSITIES = (
    ("EFFORTS/LIGHT", "Light", "effort_light"),
    ("EFFORTS/HEAVY", "Heavy", "effort_heavy"),
)
# (label, file-name code)
_TRANSITIONS = (("Heavy Medium", "H2M"), ("Medium Light", "M2L"))
# Folder names that differ from "<health> Transition <label>" in the reference
# ("Injured Transtions Heavy Medium", with the typo fixed but the plural kept).
_TRANSITION_FOLDER_NAMES = {("Injured", "H2M"): "Injured Transitions Heavy Medium"}


class BreathingError(ValueError):
    """A problem with the request the user can fix; the message is shown as-is."""


@dataclass(frozen=True)
class HealthWord:
    """A health state and its words in file names (Breath/Effort and Transitions spell them differently)."""

    name: str  # "Healthy"
    breath_word: str  # "default"
    transition_word: str  # "Normal"
    built_in: bool = False


CORE_HEALTH_WORDS = tuple(
    HealthWord(health, _HEALTH_WORD[health], _TRANSITION_HEALTH_WORD[health], built_in=True)
    for health in HEALTH_STATES
)


@dataclass(frozen=True)
class BreathingCategory:
    mode: str
    name: str  # the category folder: "Healthy Effort Heavy", "Healthy Idle"
    folder: str  # path under BREATHING: "EFFORTS/HEAVY"
    health_word: str
    kind: str  # "effort_heavy", "xtra_light", "H2M", ...
    # Transitions only: the Weak ones use "_CROSS_in_01A" instead of "_Inhale_CROSS_01A".
    in_out_after_character: bool = True
    # What the dialog lists, when it differs from the folder ("Healthy Extra Light"
    # for "Healthy Idle"). The folder name still finds it when searched or in a marker.
    display_name: str = ""
    # Added to this project in the category editor (see breathing_custom.py), not built in.
    custom: bool = False
    creature: str = STANDARD
    top_folder: str = TOP_FOLDER
    style: str = STYLE_VOX_BREATH
    # (inhale, exhale) subfolders of the category folder, if they're split ("Inhale", "Exhale").
    direction_folders: tuple[str, ...] = ()
    digits: int = 2  # how many digits the number has at least (_01, or _001)

    @property
    def label(self) -> str:
        """The name the dialog shows."""
        return self.display_name or self.name

    @property
    def alias(self) -> str | None:
        """The folder name, when it also finds the category but isn't listed ("Healthy Jog")."""
        if self.creature != STANDARD or self.name == self.label:
            return None  # xeno folder names ("Healthy", "Idle") are shared by several categories
        return self.name

    @property
    def path(self) -> str:
        return f"{self.top_folder}/{self.folder}/{self.name}"

    @property
    def key(self) -> str:
        """Tells categories apart (tic types share a folder); what Pre-existing is remembered under."""
        return f"{self.path}/{self.kind}" if self.style == STYLE_TIC else self.path

    def region_folders(self) -> list[str]:
        """The folders this category's regions go in."""
        if not self.direction_folders:
            return [self.path]
        return [f"{self.path}/{folder}" for folder in self.direction_folders]

    def stem(self, character: str, direction: str | None) -> str:
        """Everything before the number, e.g. "vox_breath_default_effort_heavy_CROSS_in_"."""
        character = character.strip().upper()
        word = "Inhale" if direction == IN else "Exhale"
        if self.style == STYLE_TIC:
            return f"VOX_{character}_{self.kind}_"
        if self.style == STYLE_STEALTH:
            return f"VOX_BRTH_{character}_{self.kind}_{word}_"
        if self.in_out_after_character:
            return f"vox_breath_{self.health_word}_{self.kind}_{character}_{direction}_"
        return f"vox_breath_{self.health_word}_{self.kind}_{word}_{character}_"

    def prefix(self, character: str, direction: str | None) -> str:
        """The full region name before the number: folder(s) and stem."""
        folder = self.path
        if self.direction_folders:
            folder += "/" + self.direction_folders[0 if direction == IN else 1]
        return f"{folder}/{self.stem(character, direction)}"

    def number(self, number: int) -> str:
        return f"{number:0{self.digits}d}"


def _build_categories() -> tuple[BreathingCategory, ...]:
    categories = []
    for folder, label, shown, kind in _BREATH_INTENSITIES:
        for health in HEALTH_STATES:
            categories.append(
                BreathingCategory(
                    BREATH, f"{health} {label}", folder, _HEALTH_WORD[health], kind, display_name=f"{health} {shown}"
                )
            )
    for folder, label, kind in _EFFORT_INTENSITIES:
        for health in HEALTH_STATES:
            name = f"{health} {label}" if health == "Heavily Injured" else f"{health} Effort {label}"
            categories.append(BreathingCategory(EFFORT, name, folder, _HEALTH_WORD[health], kind))
    for label, code in _TRANSITIONS:
        for health in HEALTH_STATES:
            categories.append(
                BreathingCategory(
                    TRANSITION,
                    _TRANSITION_FOLDER_NAMES.get((health, code), f"{health} Transition {label}"),
                    "TRANSITIONS",
                    _TRANSITION_HEALTH_WORD[health],
                    code,
                    in_out_after_character=health == "Weak",
                )
            )
    return tuple(categories)


CATEGORIES = _build_categories()

# -- xeno categories (folders and words copied from the XENO_BREATHING reference) ----

# Cross Xeno: (folder under CROSS_XENO/Breathing, what the dialog shows, file-name word, mode)
_CROSS_INTENSITIES = (
    ("Idle", "Idle (Extra Light)", "xtra_light", BREATH),
    ("Light(Walk)", "Light (Walk)", "light", BREATH),
    ("Medium(Jog)", "Medium (Jog)", "medium", BREATH),
    ("Heavy(Sprint)", "Heavy (Sprint)", "heavy", BREATH),
    ("Effort(Light) -Crouch Idle+Walk", "Effort Light (Crouch Idle+Walk)", "effort_light", EFFORT),
    ("Effort(Heavy) - Crouch Full Speed Walk", "Effort Heavy (Crouch Full Speed Walk)", "effort_heavy", EFFORT),
)
_CROSS_HEALTH = ("Healthy", "Injured")
# Cross Xeno tics: (folder under CROSS_XENO/Breathing_TICS, what the dialog shows, file-name word).
# The doubled "Mumble_Mumble" is as in the reference.
_CROSS_TICS = (
    ("Idle", "Idle Mumble Confused", "Mumble_Confused"),
    ("Idle", "Idle Mumble Stable", "Mumble_Stable"),
    ("Idle", "Idle Mumble Story", "Mumble_Story"),
    ("Idle", "Idle Tics Agitated", "Tics_Agitated"),
    ("Idle", "Idle Tics Environment Calm", "Tics_Environment_Calm"),
    ("Jog", "Jog Mumble Confused", "Jog_Mumble_Mumble_Confused"),
    ("Jog", "Jog Mumble Stable", "Jog_Mumble_Mumble_Stable"),
    ("Jog", "Jog Mumble Story", "Jog_Mumble_Story"),
    ("Jog", "Jog Mumble Story Confused", "Jog_Mumble_Story_Confused"),
)
# Stealth Xeno: (folder under STEALTH_XENO/Breathing, what the dialog shows, intensity code)
_STEALTH_INTENSITIES = (("Idle", "Idle (Extra Light)", "XL"), ("Medium(Sprint)", "Medium (Sprint)", "M"))
# Stealth Xeno tics: (folder under STEALTH_XENO/Breathing_TICs, what the dialog shows, file-name word)
_STEALTH_TICS = (
    ("Mumble_Fear (Plays when idle or running)", "Mumble Fear", "Mumble_Fear"),
    ("Mumble_Hate (Plays when idle or running)", "Mumble Hate", "Mumble_Hate"),
    ("Weeping (Plays when idle or Running)", "Weeping", "Weeping"),
)


def _build_xeno_categories() -> tuple[BreathingCategory, ...]:
    xeno = {"top_folder": XENO_TOP_FOLDER}
    categories = []
    for folder, shown, kind, mode in _CROSS_INTENSITIES:
        for health in _CROSS_HEALTH:
            categories.append(
                BreathingCategory(
                    mode, health, f"CROSS_XENO/Breathing/{folder}", _HEALTH_WORD[health], kind,
                    display_name=f"{health} {shown}", creature=CROSS_XENO,
                    direction_folders=("Inhale", "Exhale"), digits=3, **xeno,
                )
            )  # fmt: skip
    for folder, shown, kind in _CROSS_TICS:
        categories.append(
            BreathingCategory(
                TIC, folder, "CROSS_XENO/Breathing_TICS", "", kind,
                display_name=shown, creature=CROSS_XENO, style=STYLE_TIC, **xeno,
            )
        )  # fmt: skip
    for folder, shown, kind in _STEALTH_INTENSITIES:
        categories.append(
            BreathingCategory(
                BREATH, folder, "STEALTH_XENO/Breathing", "", kind,
                display_name=shown, creature=STEALTH_XENO, style=STYLE_STEALTH,
                direction_folders=("Inhales", "Exhales"), **xeno,
            )
        )  # fmt: skip
    for folder, shown, kind in _STEALTH_TICS:
        categories.append(
            BreathingCategory(
                TIC, folder, "STEALTH_XENO/Breathing_TICs", "", kind,
                display_name=shown, creature=STEALTH_XENO, style=STYLE_TIC, **xeno,
            )
        )  # fmt: skip
    return tuple(categories)


XENO_CATEGORIES = _build_xeno_categories()


def _built_in_folders() -> tuple[str, ...]:
    """Every folder under BREATHING the built-in categories use, parents included, parents first."""
    folders: list[str] = []
    for category in CATEGORIES:
        parts = category.folder.split("/")
        for depth in range(1, len(parts) + 1):
            folder = "/".join(parts[:depth])
            if folder not in folders:
                folders.append(folder)
    return tuple(folders)


BUILT_IN_FOLDERS = _built_in_folders()

# `custom` below is a breathing_custom.BreathingCustom (a project's added categories), or None for built-ins only.


def all_categories(custom=None) -> tuple[BreathingCategory, ...]:
    """The Standard categories: built-in plus the project's added ones."""
    return CATEGORIES + (tuple(custom.breathing_categories()) if custom is not None else ())


def modes_for(creature: str) -> tuple[str, ...]:
    return _CREATURE_MODES[creature]


def categories_for(mode: str, custom=None, creature: str = STANDARD) -> list[BreathingCategory]:
    pool = all_categories(custom) if creature == STANDARD else XENO_CATEGORIES
    return [category for category in pool if category.mode == mode and category.creature == creature]


def find_category(mode: str, name: str, custom=None, creature: str = STANDARD) -> BreathingCategory | None:
    """The category with this dialog name or folder name (any capitalization)."""
    key = name.strip().lower()
    return next(
        (c for c in categories_for(mode, custom, creature) if key in (c.label.lower(), (c.alias or "").lower())),
        None,
    )


def labels_for(mode: str, custom=None, creature: str = STANDARD) -> list[str]:
    """What the dialog lists for a mode."""
    return [category.label for category in categories_for(mode, custom, creature)]


def search_aliases(mode: str, custom=None, creature: str = STANDARD) -> dict[str, str]:
    """Folder names that aren't listed but should still find their category: {"Healthy Jog": "Healthy Medium"}."""
    return {c.alias: c.label for c in categories_for(mode, custom, creature) if c.alias}


def directions(choice: str, count: int) -> list[str]:
    """The in/out direction of each of `count` items (timeline order) for a dialog choice."""
    if choice == ALL_IN:
        return [IN] * count
    if choice == ALL_OUT:
        return [OUT] * count
    if choice in (COMBO_IN_FIRST, COMBO_OUT_FIRST):
        first, second = (IN, OUT) if choice == COMBO_IN_FIRST else (OUT, IN)
        return [first if index % 2 == 0 else second for index in range(count)]
    raise BreathingError(f"Unknown direction choice {choice!r}.")


def set_sizes(count: int, sets: int, per_set: int) -> list[int]:
    """Items per transition set: `per_set` each, the last set takes whatever remains.

    14 items, 3 sets of 4 -> [4, 4, 6]. Errors if the last set would be empty.
    """
    if sets < 1 or per_set < 1:
        raise BreathingError("Sets and items per set must both be at least 1.")
    needed = (sets - 1) * per_set + 1
    if count < needed:
        raise BreathingError(
            f"{sets} sets of {per_set} need at least {needed} items (the last set takes what remains), "
            f"but {count} are selected."
        )
    return [per_set] * (sets - 1) + [count - (sets - 1) * per_set]


def set_letters(index: int) -> str:
    """0 -> A, 25 -> Z. More than 26 items in one set is an error."""
    if not 0 <= index < 26:
        raise BreathingError("A transition set can have at most 26 items (A to Z).")
    return chr(ord("A") + index)


def _numbers_used(prefix: str, existing_names: list[str], with_letter: bool) -> set[int]:
    """Numbers already used after `prefix`, ignoring capitalization."""
    tail = r"(\d+)[A-Za-z]+" if with_letter else r"(\d+)"
    pattern = re.compile(re.escape(prefix) + tail, re.IGNORECASE)
    return {int(m.group(1)) for name in existing_names if (m := pattern.fullmatch(name.strip()))}


def _highest_number(prefix: str, existing_names: list[str], with_letter: bool) -> int:
    """Highest number already used after `prefix` (0 if none), ignoring capitalization."""
    return max(_numbers_used(prefix, existing_names, with_letter), default=0)


def breath_names(
    category: BreathingCategory,
    character: str,
    item_directions: list[str],
    existing_names: list[str],
    pre_existing: int = 0,
) -> list[str]:
    """Breath/Effort/Tic region names, numbering each direction on from the session and the pre-existing files.

    Tics have no direction: pass None for each item.
    """
    pre_existing = max(0, pre_existing)
    next_number = {}
    names = []
    for direction in item_directions:
        prefix = category.prefix(character, direction)
        if direction not in next_number:
            used = _numbers_used(prefix, existing_names, with_letter=False)
            next_number[direction] = max(max(used, default=0), pre_existing + len(used)) + 1
        names.append(f"{prefix}{category.number(next_number[direction])}")
        next_number[direction] += 1
    return names


def overlapping_pre_existing(
    category: BreathingCategory,
    character: str,
    item_directions: list[str],
    existing_names: list[str],
    pre_existing: int,
) -> list[str]:
    """Session regions (file part of the name) numbered 1..pre_existing in the directions being named.

    Those numbers belong to the files made outside the session, so they shouldn't be in it.
    """
    overlapping = []
    for direction in dict.fromkeys(item_directions):
        stem = category.stem(character, direction)
        prefix = category.prefix(character, direction)
        for number in sorted(_numbers_used(prefix, existing_names, with_letter=False)):
            if number <= pre_existing:
                overlapping.append(f"{stem}{category.number(number)}")
    return overlapping


def transition_names(
    category: BreathingCategory,
    character: str,
    direction: str,
    count: int,
    sets: int,
    per_set: int,
    existing_names: list[str],
) -> list[str]:
    """Transition region names: sets 01A, 01B, ... continuing after the highest set in the session."""
    prefix = category.prefix(character, direction)
    first_set = _highest_number(prefix, existing_names, with_letter=True) + 1
    names = []
    for set_index, size in enumerate(set_sizes(count, sets, per_set)):
        for item_index in range(size):
            names.append(f"{prefix}{first_set + set_index:02d}{set_letters(item_index)}")
    return names


@dataclass
class BreathingResult:
    regions: list
    names: list[str]
    selected: int  # unmuted selected items
    already_named_items: int = 0  # skipped: a region in this category's folder already covers them
    # Session regions numbered within the pre-existing range (see overlapping_pre_existing).
    overlapping_pre_existing: list[str] = field(default_factory=list)


def run_breathing(
    project,
    category: BreathingCategory,
    character: str,
    direction_choice: str,
    sets: int = 1,
    per_set: int = 1,
    existing_regions=None,
    pre_existing: int = 0,
) -> BreathingResult:
    """One region per unmuted selected item (timeline order), named for this category.

    Transitions take `direction_choice` ALL_IN or ALL_OUT (no combos) and are split
    into sets; Breath/Effort ignore sets, and Transitions ignore pre_existing
    (see the module docstring). Tics ignore the direction and sets.
    existing_regions defaults to the project's own regions (read from Reaper).
    Items already covered by a region in this category's folder(s) are skipped,
    like Name Regions does, so running it twice doesn't name anything twice.
    Nothing is created if the request is invalid.
    """
    from tnm_vofx.region_tool import reaper_actions

    if not character.strip():
        raise BreathingError("Pick a Character.")
    if existing_regions is None:
        existing_regions = reaper_actions.read_existing_regions(project)
    existing_names = [region.name for region in existing_regions]
    selected = reaper_actions.get_unmuted_selected_items_sorted(project)
    folders = category.region_folders()
    items = [
        item
        for item in selected
        if not any(reaper_actions.is_already_named(item, folder, existing_regions) for folder in folders)
    ]
    skipped = len(selected) - len(items)
    if not items:
        return BreathingResult([], [], len(selected), skipped)

    if category.mode == TIC:
        item_directions = [None] * len(items)
        names = breath_names(category, character, item_directions, existing_names, pre_existing)
        overlapping = overlapping_pre_existing(category, character, item_directions, existing_names, pre_existing)
    elif category.mode == TRANSITION:
        if direction_choice not in (ALL_IN, ALL_OUT):
            raise BreathingError("Transitions are all Inhale or all Exhale.")
        direction = IN if direction_choice == ALL_IN else OUT
        names = transition_names(category, character, direction, len(items), sets, per_set, existing_names)
        overlapping = []
    else:
        item_directions = directions(direction_choice, len(items))
        names = breath_names(category, character, item_directions, existing_names, pre_existing)
        overlapping = overlapping_pre_existing(category, character, item_directions, existing_names, pre_existing)

    assignments = [reaper_actions.RegionAssignment(item, name) for item, name in zip(items, names)]
    regions = reaper_actions.create_regions(project, assignments)
    return BreathingResult(regions, names, len(selected), skipped, overlapping)
