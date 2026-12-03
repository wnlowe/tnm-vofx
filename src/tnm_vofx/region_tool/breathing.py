"""Breathing regions: names for breaths, efforts, transitions and tics.

Kept free of Qt imports so it's unit-testable without Reaper (see tests/test_breathing.py).

Region names are full paths in the delivery layout, so rendering with $region
rebuilds the folder tree. Everything sits under the character's folder (the
Character uppercased, spaces as underscores; see reaper_actions.character_folder),
then Breathing, then one folder per type. The deepest folder of every breath,
effort and transition splits into Inhale and Exhale; tics have no in/out:

    MALE_01/Breathing/GR/Healthy_Effort_Heavy/Inhale/vox_breath_default_effort_heavy_MALE_01_in_01
    MALE_01/Breathing/GR/Healthy_Transition_Heavy/Inhale/vox_breath_Normal_H2M_Inhale_MALE_01_01A
    MALE_01/Breathing/Xeno/Healthy/Effort_Heavy/Exhale/vox_breath_default_effort_heavy_MALE_01_out_001
    MALE_01/Breathing/Xeno/TICS/Mumble_Fear (Plays when idle or running)/VOX_MALE_01_Mumble_Fear_01
    MALE_01/Breathing/Stealth Xeno/Breathing_Idle/Inhale/VOX_BRTH_XENO_STEALTH_M_01_XL_Inhale_01
    MALE_01/Breathing/Stealth Xeno/TICS/Weeping (Plays when idle or running)/VOX_MALE_01_Weeping_01
    ENEMY_MALE_01/Breathing/Guardian/Exhale/vox_breath_xeno_guardian_ENEMY_MALE_01_out_001

The Standard type's folder is GR. Its folders are flat: "<Health>_<Intensity>",
e.g. Healthy_Extra_Light, Heavily_Injured_Effort_Light, Weak_Transition_Heavy
(Transition_Heavy is Heavy > Medium, Transition_Light is Medium > Light). Xeno
folders are nested by health. File names are unchanged from the reference sets
(_DNE_TNM/Dev/BREATHING_REF and _DNE_TNM/Match Files/BREATHING REF/XENO_BREATHING),
quirks included, except: every heavily-injured file uses "Heavily_Injured", and
Standard numbers are two digits (_01, not _001).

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

Stealth Xeno intensities are coded XL (idle), M (running) and H (attack), and their
file names shorten the character to its gender and number (MALE_01 -> M_01). Guardian
has no intensities: one category, with Inhale and Exhale.

Xeno and Guardian breaths have three-digit numbers. Tics have no in/out
and are numbered like breaths (Pre-existing included), per tic type. The
character part of a file name is the Character uppercased with spaces as underscores.
"""

import re
from dataclasses import dataclass, field

from tnm_vofx.region_tool import reaper_actions

BREATHING_FOLDER = "Breathing"
DIRECTION_FOLDERS = ("Inhale", "Exhale")
TICS_FOLDER = "TICS"

BREATH = "Breath"
EFFORT = "Effort"
TRANSITION = "Transition"
TIC = "Tic"
MODES = (BREATH, EFFORT, TRANSITION)  # Standard breathing (and what the category editor can add)

# Types in the dialog: each has its own modes, categories and folder under Breathing.
STANDARD = "Standard"
XENO = "Xeno"
STEALTH_XENO = "Stealth Xeno"
GUARDIAN = "Guardian"
CREATURES = (STANDARD, XENO, STEALTH_XENO, GUARDIAN)
CREATURE_FOLDERS = {STANDARD: "GR", XENO: "Xeno", STEALTH_XENO: "Stealth Xeno", GUARDIAN: "Guardian"}
STANDARD_FOLDER = CREATURE_FOLDERS[STANDARD]
_CREATURE_MODES = {STANDARD: MODES, XENO: (BREATH, EFFORT, TIC), STEALTH_XENO: (BREATH, TIC), GUARDIAN: (BREATH,)}

# How a category builds its file names (see BreathingCategory.stem).
STYLE_VOX_BREATH = "vox_breath"  # vox_breath_default_heavy_MALE_01_in_01
STYLE_STEALTH = "stealth"  # VOX_BRTH_XENO_STEALTH_M_01_XL_Inhale_01
STYLE_GUARDIAN = "guardian"  # vox_breath_xeno_guardian_ENEMY_MALE_01_out_001
STYLE_TIC = "tic"  # VOX_MALE_01_Mumble_Fear_01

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

# (mode, intensity in the folder name, file-name word, the reference's old folder names for it)
# Old names ("Healthy Jog", "Healthy Transition Heavy Medium") still find the category
# when searched or in a marker; "{h}" is the health state.
_STANDARD_INTENSITIES = (
    (BREATH, "Extra_Light", "xtra_light", ("{h} Idle",)),
    (BREATH, "Light", "light", ()),
    (BREATH, "Medium", "medium", ("{h} Jog",)),
    (BREATH, "Heavy", "heavy", ("{h} Sprint",)),
    (EFFORT, "Effort_Light", "effort_light", ()),
    (EFFORT, "Effort_Heavy", "effort_heavy", ()),
    (TRANSITION, "Transition_Heavy", "H2M", ("{h} Transition Heavy Medium",)),
    (TRANSITION, "Transition_Light", "M2L", ("{h} Transition Medium Light",)),
)
# Old names that don't follow the pattern above: "Heavily Injured" efforts had no
# "Effort", and the reference spelled one transition folder "Injured Transtions Heavy Medium".
_EXTRA_ALIASES = {
    ("Heavily Injured", "Effort_Light"): ("Heavily Injured Light",),
    ("Heavily Injured", "Effort_Heavy"): ("Heavily Injured Heavy",),
    ("Injured", "Transition_Heavy"): ("Injured Transitions Heavy Medium",),
}


def folder_word(text: str) -> str:
    """A name as a flat folder name: "Heavily Injured Light" -> "Heavily_Injured_Light"."""
    return "_".join(text.split())


def gender_code(character: str) -> str:
    """The gender and number in a character folder name: "MALE_01" -> "M_01", "ENEMY_FEMALE_02" -> "F_02".

    A name without them is returned unchanged.
    """
    found = re.search(r"(?:^|_)(FE)?MALE_(\d+)(?=_|$)", character)
    if found is None:
        return character
    return f"{'F' if found[1] else 'M'}_{found[2]}"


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
    name: str  # the category folder: "Healthy_Effort_Heavy", "Effort_Heavy", "Breathing_Idle"
    folder: str  # path under Breathing: "GR", "Xeno/Healthy", "Stealth Xeno/TICS"; "" for Guardian
    health_word: str
    kind: str  # "effort_heavy", "xtra_light", "H2M", ...
    # Transitions only: the Weak ones use "_MALE_01_in_01A" instead of "_Inhale_MALE_01_01A".
    in_out_after_character: bool = True
    # What the dialog lists, when it isn't the folder name with spaces ("Healthy Idle (Extra Light)").
    display_name: str = ""
    # Other names that find it when searched or in a marker, without being listed ("Healthy Jog").
    aliases: tuple[str, ...] = ()
    # Added to this project in the category editor (see breathing_custom.py), not built in.
    custom: bool = False
    creature: str = STANDARD
    style: str = STYLE_VOX_BREATH
    # (inhale, exhale) subfolders of the category folder; tics have none.
    direction_folders: tuple[str, ...] = DIRECTION_FOLDERS
    digits: int = 2  # how many digits the number has at least (_01, or _001)

    @property
    def label(self) -> str:
        """The name the dialog shows."""
        return self.display_name or self.name.replace("_", " ")

    @property
    def path(self) -> str:
        """The category folder below the character's folder: "Breathing/GR/Healthy_Light"."""
        return "/".join(part for part in (BREATHING_FOLDER, self.folder, self.name) if part)

    @property
    def key(self) -> str:
        """Tells categories apart; what Pre-existing is remembered under (with the character)."""
        return self.path

    def full_path(self, character: str) -> str:
        """The category folder for a character: "MALE_01/Breathing/GR/Healthy_Light"."""
        return f"{reaper_actions.character_folder(character)}/{self.path}"

    def region_folders(self, character: str) -> list[str]:
        """The folders this category's regions go in, for a character."""
        if not self.direction_folders:
            return [self.full_path(character)]
        return [f"{self.full_path(character)}/{folder}" for folder in self.direction_folders]

    def stem(self, character: str, direction: str | None) -> str:
        """Everything in the file name before the number, e.g. "vox_breath_default_effort_heavy_MALE_01_in_"."""
        character = reaper_actions.character_folder(character)  # "Male 01" -> "MALE_01", as in the folder
        word = "Inhale" if direction == IN else "Exhale"
        if self.style == STYLE_TIC:
            return f"VOX_{character}_{self.kind}_"
        if self.style == STYLE_STEALTH:
            return f"VOX_BRTH_XENO_STEALTH_{gender_code(character)}_{self.kind}_{word}_"
        if self.style == STYLE_GUARDIAN:
            return f"vox_breath_xeno_guardian_{character}_{direction}_"
        if self.in_out_after_character:
            return f"vox_breath_{self.health_word}_{self.kind}_{character}_{direction}_"
        return f"vox_breath_{self.health_word}_{self.kind}_{word}_{character}_"

    def prefix(self, character: str, direction: str | None) -> str:
        """The full region name before the number: folder(s) and stem."""
        folder = self.full_path(character)
        if self.direction_folders:
            folder += "/" + self.direction_folders[0 if direction == IN else 1]
        return f"{folder}/{self.stem(character, direction)}"

    def number(self, number: int) -> str:
        return f"{number:0{self.digits}d}"


def _build_categories() -> tuple[BreathingCategory, ...]:
    categories = []
    for mode, intensity, kind, old_names in _STANDARD_INTENSITIES:
        for health in HEALTH_STATES:
            is_transition = mode == TRANSITION
            categories.append(
                BreathingCategory(
                    mode,
                    folder_word(f"{health} {intensity}"),
                    STANDARD_FOLDER,
                    (_TRANSITION_HEALTH_WORD if is_transition else _HEALTH_WORD)[health],
                    kind,
                    in_out_after_character=not is_transition or health == "Weak",
                    aliases=tuple(name.format(h=health) for name in old_names)
                    + _EXTRA_ALIASES.get((health, intensity), ()),
                )
            )
    return tuple(categories)


CATEGORIES = _build_categories()

# -- xeno categories (file-name words copied from the XENO_BREATHING reference) ----

# Xeno: (folder under Xeno/<health>, what the dialog shows after the health, file-name word, mode)
_XENO_INTENSITIES = (
    ("Extra_Light", "Idle (Extra Light)", "xtra_light", BREATH),
    ("Light", "Light (Walk)", "light", BREATH),
    ("Medium", "Medium (Jog)", "medium", BREATH),
    ("Heavy", "Heavy (Sprint)", "heavy", BREATH),
    ("Effort_Light", "Effort Light (Crouch Idle+Walk)", "effort_light", EFFORT),
    ("Effort_Heavy", "Effort Heavy (Crouch Full Speed Walk)", "effort_heavy", EFFORT),
)
_XENO_HEALTH = ("Healthy", "Injured")
# Stealth Xeno: (folder under Stealth Xeno, what the dialog shows, intensity code)
_STEALTH_INTENSITIES = (
    ("Breathing_Idle", "Idle (Extra Light)", "XL"),
    ("Breathing_Running", "Running", "M"),
    ("Breathing_Attack", "Attack", "H"),
)
# Tics, the same for Xeno and Stealth Xeno: (folder under <type>/TICS, what the dialog shows, file-name word)
_TICS = (
    ("Mumble_Fear (Plays when idle or running)", "Mumble Fear", "Mumble_Fear"),
    ("Mumble_Hate (Plays when idle or running)", "Mumble Hate", "Mumble_Hate"),
    ("Weeping (Plays when idle or running)", "Weeping", "Weeping"),
)


def _tic_categories(creature: str) -> list[BreathingCategory]:
    return [
        BreathingCategory(
            TIC, folder, f"{CREATURE_FOLDERS[creature]}/{TICS_FOLDER}", "", kind,
            display_name=shown, creature=creature, style=STYLE_TIC, direction_folders=(),
        )
        for folder, shown, kind in _TICS
    ]  # fmt: skip


def _build_xeno_categories() -> tuple[BreathingCategory, ...]:
    categories = []
    for folder, shown, kind, mode in _XENO_INTENSITIES:
        for health in _XENO_HEALTH:
            categories.append(
                BreathingCategory(
                    mode, folder, f"{CREATURE_FOLDERS[XENO]}/{health}", _HEALTH_WORD[health], kind,
                    display_name=f"{health} {shown}", creature=XENO, digits=3,
                )
            )  # fmt: skip
    categories += _tic_categories(XENO)
    for folder, shown, kind in _STEALTH_INTENSITIES:
        categories.append(
            BreathingCategory(
                BREATH, folder, CREATURE_FOLDERS[STEALTH_XENO], "", kind,
                display_name=shown, creature=STEALTH_XENO, style=STYLE_STEALTH,
            )
        )  # fmt: skip
    categories += _tic_categories(STEALTH_XENO)
    # Guardian has no intensities: its Inhale and Exhale sit right in Breathing/Guardian.
    categories.append(
        BreathingCategory(
            BREATH, CREATURE_FOLDERS[GUARDIAN], "", "", "", creature=GUARDIAN, style=STYLE_GUARDIAN, digits=3,
        )
    )  # fmt: skip
    return tuple(categories)


XENO_CATEGORIES = _build_xeno_categories()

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
    """The category with this dialog name, folder name or old name (any capitalization)."""
    key = name.strip().lower()
    candidates = categories_for(mode, custom, creature)

    def other_names(category: BreathingCategory) -> tuple[str, ...]:
        # Xeno folder names ("Extra_Light") are shared by several categories, so only Standard ones count.
        folder = (category.name,) if category.creature == STANDARD else ()
        return (*folder, *category.aliases)

    # A listed name wins over another category's old name.
    for names_of in (lambda c: (c.label,), other_names):
        found = next((c for c in candidates if key in (n.lower() for n in names_of(c))), None)
        if found is not None:
            return found
    return None


def labels_for(mode: str, custom=None, creature: str = STANDARD) -> list[str]:
    """What the dialog lists for a mode."""
    return [category.label for category in categories_for(mode, custom, creature)]


def search_aliases(mode: str, custom=None, creature: str = STANDARD) -> dict[str, str]:
    """Old names that aren't listed but should still find their category: {"Healthy Jog": "Healthy Medium"}."""
    return {alias: c.label for c in categories_for(mode, custom, creature) for alias in c.aliases}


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
    if not character.strip():
        raise BreathingError("Pick a Character.")
    if existing_regions is None:
        existing_regions = reaper_actions.read_existing_regions(project)
    existing_names = [region.name for region in existing_regions]
    selected = reaper_actions.get_unmuted_selected_items_sorted(project)
    folders = category.region_folders(character)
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
