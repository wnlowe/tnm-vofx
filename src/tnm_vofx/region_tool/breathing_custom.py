"""Breathing categories, folders and health words added to a project in the category editor.

Kept free of Qt imports so it's unit-testable without Reaper (see tests/test_breathing_custom.py).

The built-in categories (breathing.py) are locked. On top of them a project can add:
- folders under BREATHING (anywhere, built-in folders included, e.g. EFFORTS/CLIMB);
- categories in any folder, each with a mode, a health word and a file-name word
  (Transitions: a code like H2M plus where in/out goes in the name);
- health words beyond the core four, each with a Breath/Effort and a Transition word.

Everything added can be renamed or removed; it's saved inside the .rpp (project
ExtState), and can be imported from another .rpp (new entries are added, entries
this project already has are kept as they are).
"""

import json
import re
from dataclasses import asdict, dataclass, field, replace

from tnm_vofx.region_tool import breathing as b
from tnm_vofx.region_tool.breathing import BreathingCategory, BreathingError, HealthWord

EXT_STATE_SECTION = "tnm_vofx"
EXT_STATE_KEY = "breathing_json"
_FORMAT_VERSION = 1

_WORD = re.compile(r"[A-Za-z0-9_]+")


@dataclass(frozen=True)
class CustomCategory:
    mode: str
    folder: str  # path under BREATHING: "PANTING", "EFFORTS/CLIMB"
    name: str  # the category folder and what the dialog lists: "Healthy Panting"
    health: str  # a HealthWord name: "Healthy"
    kind: str  # file-name word ("panting") or, for Transitions, the code ("L2X")
    # Transitions only: True -> "_CROSS_in_01A", False -> "_Inhale_CROSS_01A". Breath/Effort always True.
    in_out_after_character: bool = True

    @property
    def path(self) -> str:
        return f"{b.TOP_FOLDER}/{self.folder}/{self.name}"


def file_word(text: str) -> str:
    """A file-name word from a name: "Extra Panting!" -> "extra_panting"."""
    return "_".join(part.lower() for part in re.findall(r"[A-Za-z0-9]+", text))


def transition_word(text: str) -> str:
    """A Transition file-name word from a name, case kept: "Heavily Injured" -> "Heavily_Injured"."""
    return "_".join(re.findall(r"[A-Za-z0-9]+", text))


def suggested_kind(name: str, health: str) -> str:
    """File-name word for a category name, without its health word: ("Weak Panting", "Weak") -> "panting"."""
    if health and name.strip().lower().startswith(health.lower() + " "):
        name = name.strip()[len(health) + 1 :]
    return file_word(name)


def _check_segment(name: str, what: str) -> str:
    name = name.strip()
    if not name:
        raise BreathingError(f"The {what} needs a name.")
    if "/" in name or "\\" in name:
        raise BreathingError(f'A {what} name can\'t contain "/" or "\\".')
    return name


def _check_word(word: str, what: str) -> str:
    word = word.strip()
    if not _WORD.fullmatch(word):
        raise BreathingError(f"The {what} can only use letters, digits and _ (no spaces).")
    return word


def _parent(path: str) -> str:
    return path.rpartition("/")[0]


def is_within(path: str, folder: str) -> bool:
    """True if `path` is `folder` or inside it (any capitalization)."""
    path, folder = path.lower(), folder.lower()
    return path == folder or path.startswith(folder + "/")


@dataclass
class MergeReport:
    added: list[str] = field(default_factory=list)  # "Health word Exhausted", "Folder PANTING", ...
    kept: list[str] = field(default_factory=list)  # already here (this project's version kept) or not valid here


@dataclass
class BreathingCustom:
    health_words: list[HealthWord] = field(default_factory=list)  # added ones only
    folders: list[str] = field(default_factory=list)  # added folder paths, parents before children
    categories: list[CustomCategory] = field(default_factory=list)

    # -- lookups ---------------------------------------------------------------

    def all_health_words(self) -> list[HealthWord]:
        return [*b.CORE_HEALTH_WORDS, *self.health_words]

    def health_word(self, name: str) -> HealthWord | None:
        key = name.strip().lower()
        return next((h for h in self.all_health_words() if h.name.lower() == key), None)

    def all_folders(self) -> list[str]:
        return [*b.BUILT_IN_FOLDERS, *self.folders]

    def folder_exists(self, path: str) -> bool:
        return path.lower() in (f.lower() for f in self.all_folders())

    def is_custom_folder(self, path: str) -> bool:
        return path.lower() in (f.lower() for f in self.folders)

    def to_breathing_category(self, category: CustomCategory) -> BreathingCategory | None:
        health = self.health_word(category.health)
        if health is None:
            return None
        is_transition = category.mode == b.TRANSITION
        return BreathingCategory(
            category.mode,
            category.name,
            category.folder,
            health.transition_word if is_transition else health.breath_word,
            category.kind,
            in_out_after_character=category.in_out_after_character if is_transition else True,
            custom=True,
        )

    def breathing_categories(self) -> list[BreathingCategory]:
        """The added categories, ready to name regions (see breathing.categories_for)."""
        return [c for c in map(self.to_breathing_category, self.categories) if c is not None]

    def default_mode(self, folder: str) -> str:
        """The mode of the categories already in (or under) a folder; Breath if there are none."""
        for category in b.all_categories(self):
            if is_within(category.folder, folder):
                return category.mode
        return b.BREATH

    def _child_names(self, parent: str) -> list[str]:
        """Names of the folders and categories directly in `parent` (lowercased)."""
        names = [f.rpartition("/")[2].lower() for f in self.all_folders() if _parent(f).lower() == parent.lower()]
        names += [c.name.lower() for c in b.all_categories(self) if c.folder.lower() == parent.lower()]
        return names

    # -- folders ---------------------------------------------------------------

    def add_folder(self, parent: str, name: str) -> str:
        """Add a folder under `parent` ("" = straight under BREATHING); returns its path."""
        name = _check_segment(name, "folder")
        if parent and not self.folder_exists(parent):
            raise BreathingError(f'There is no folder "{parent}".')
        if name.lower() in self._child_names(parent):
            raise BreathingError(f'"{parent or b.TOP_FOLDER}" already has something called "{name}".')
        path = f"{parent}/{name}" if parent else name
        self.folders.append(path)
        return path

    def rename_folder(self, path: str, new_name: str) -> list[tuple[BreathingCategory, BreathingCategory]]:
        """Rename an added folder; returns (before, after) for every category whose regions move."""
        if not self.is_custom_folder(path):
            raise BreathingError("Built-in folders can't be renamed.")
        new_name = _check_segment(new_name, "folder")
        parent = _parent(path)
        old_name = path.rpartition("/")[2]
        if new_name.lower() != old_name.lower() and new_name.lower() in self._child_names(parent):
            raise BreathingError(f'"{parent or b.TOP_FOLDER}" already has something called "{new_name}".')
        new_path = f"{parent}/{new_name}" if parent else new_name

        def moved(folder: str) -> str:
            return new_path + folder[len(path) :] if is_within(folder, path) else folder

        before = self.breathing_categories()
        self.folders = [moved(f) for f in self.folders]
        self.categories = [replace(c, folder=moved(c.folder)) for c in self.categories]
        return [(old, new) for old, new in zip(before, self.breathing_categories()) if old.path != new.path]

    def remove_folder(self, path: str) -> list[CustomCategory]:
        """Remove an added folder with everything in it; returns the categories removed."""
        if not self.is_custom_folder(path):
            raise BreathingError("Built-in folders can't be removed.")
        removed = [c for c in self.categories if is_within(c.folder, path)]
        self.folders = [f for f in self.folders if not is_within(f, path)]
        self.categories = [c for c in self.categories if not is_within(c.folder, path)]
        return removed

    # -- categories ------------------------------------------------------------

    def check_category(self, category: CustomCategory, replacing: CustomCategory | None = None) -> CustomCategory:
        """The category tidied up, or BreathingError saying what's wrong."""
        if category.mode not in b.MODES:
            raise BreathingError(f"Unknown mode {category.mode!r}.")
        name = _check_segment(category.name, "category")
        what = "Transition code" if category.mode == b.TRANSITION else "file-name word"
        kind = _check_word(category.kind, what)
        if not category.folder or not self.folder_exists(category.folder):
            raise BreathingError("Pick a folder for the category.")
        health = self.health_word(category.health)
        if health is None:
            raise BreathingError(f'There is no health word "{category.health}".')
        category = replace(
            category,
            name=name,
            kind=kind,
            health=health.name,
            in_out_after_character=category.in_out_after_character if category.mode == b.TRANSITION else True,
        )

        others = [c for c in self.categories if c != replacing]
        everyone = [*b.CATEGORIES, *[c for c in map(self.to_breathing_category, others) if c is not None]]
        if any(c.path.lower() == category.path.lower() for c in everyone):
            raise BreathingError(f'"{category.folder}" already has a category called "{name}".')
        if any(c.mode == category.mode and name.lower() in (c.name.lower(), c.label.lower()) for c in everyone):
            raise BreathingError(f'There is already a {category.mode} category called "{name}".')
        if name.lower() in (f.rpartition("/")[2].lower() for f in self.all_folders() if _parent(f).lower() == category.folder.lower()):
            raise BreathingError(f'"{category.folder}" already has a folder called "{name}".')
        return category

    def add_category(self, category: CustomCategory) -> CustomCategory:
        category = self.check_category(category)
        self.categories.append(category)
        return category

    def add_categories(self, categories: list[CustomCategory]) -> list[CustomCategory]:
        """Add several at once: all of them, or (on any problem) none."""
        trial = BreathingCustom(list(self.health_words), list(self.folders), list(self.categories))
        added = [trial.add_category(c) for c in categories]
        self.categories = trial.categories
        return added

    def update_category(
        self, old: CustomCategory, new: CustomCategory
    ) -> tuple[BreathingCategory, BreathingCategory] | None:
        """Replace `old`; returns (before, after) if its region names change, else None."""
        new = self.check_category(new, replacing=old)
        before = self.to_breathing_category(old)
        self.categories[self.categories.index(old)] = new
        after = self.to_breathing_category(new)
        if before is None or after is None or _same_names(before, after):
            return None
        return before, after

    def remove_category(self, category: CustomCategory) -> None:
        self.categories.remove(category)

    # -- health words ----------------------------------------------------------

    def check_health_word(self, word: HealthWord, replacing: str | None = None) -> HealthWord:
        name = word.name.strip()
        if not name:
            raise BreathingError("The health word needs a name.")
        if "/" in name:
            raise BreathingError('A health word name can\'t contain "/".')
        word = HealthWord(
            name,
            _check_word(word.breath_word, "Breath/Effort word"),
            _check_word(word.transition_word, "Transition word"),
        )
        existing = self.health_word(name)
        if existing is not None and (replacing is None or existing.name.lower() != replacing.lower()):
            raise BreathingError(f'There is already a health word called "{existing.name}".')
        return word

    def add_health_word(self, word: HealthWord) -> HealthWord:
        word = self.check_health_word(word)
        self.health_words.append(word)
        return word

    def update_health_word(self, old_name: str, word: HealthWord) -> list[tuple[BreathingCategory, BreathingCategory]]:
        """Edit an added health word; categories using it follow. Returns those whose region names change."""
        old = self.health_word(old_name)
        if old is None or old.built_in:
            raise BreathingError("The core health words can't be edited.")
        word = self.check_health_word(word, replacing=old.name)
        before = self.breathing_categories()
        self.health_words[self.health_words.index(old)] = word
        self.categories = [
            replace(c, health=word.name) if c.health.lower() == old.name.lower() else c for c in self.categories
        ]
        return [(o, n) for o, n in zip(before, self.breathing_categories()) if not _same_names(o, n)]

    def remove_health_word(self, name: str) -> None:
        word = self.health_word(name)
        if word is None or word.built_in:
            raise BreathingError("The core health words can't be removed.")
        users = [c.name for c in self.categories if c.health.lower() == word.name.lower()]
        if users:
            raise BreathingError(
                f'"{word.name}" is used by {len(users)} categor{"y" if len(users) == 1 else "ies"} '
                f"({', '.join(users[:3])}{', ...' if len(users) > 3 else ''}). Change or remove those first."
            )
        self.health_words.remove(word)

    # -- import ----------------------------------------------------------------

    def merge(self, other: "BreathingCustom") -> MergeReport:
        """Add what `other` has and this project doesn't; anything already here is kept as it is."""
        report = MergeReport()
        for word in other.health_words:
            try:
                self.add_health_word(word)
                report.added.append(f"Health word {word.name}")
            except BreathingError:
                report.kept.append(f"Health word {word.name}")
        for folder in other.folders:
            if self.folder_exists(folder):
                continue  # already here: nothing to report
            try:
                self.add_folder(_parent(folder), folder.rpartition("/")[2])
                report.added.append(f"Folder {folder}")
            except BreathingError:
                report.kept.append(f"Folder {folder}")
        for category in other.categories:
            try:
                self.add_category(category)
                report.added.append(f"Category {category.name}")
            except BreathingError:
                report.kept.append(f"Category {category.name}")
        return report

    # -- saving ----------------------------------------------------------------

    def to_json(self) -> str:
        data = {
            "version": _FORMAT_VERSION,
            "health_words": [
                {"name": h.name, "breath_word": h.breath_word, "transition_word": h.transition_word}
                for h in self.health_words
            ],
            "folders": list(self.folders),
            "categories": [asdict(c) for c in self.categories],
        }
        text = json.dumps(data, separators=(",", ":"))
        # Never contain ' or `, so Reaper always saves the value in the .rpp as '...'
        # (see settings.read_rpp_ext_state). Both only occur inside JSON strings.
        return text.replace("'", "\\u0027").replace("`", "\\u0060")

    @classmethod
    def from_json(cls, text: str) -> "BreathingCustom":
        """Tolerant: a missing or damaged value gives an empty set, a bad entry is skipped."""
        custom = cls()
        try:
            data = json.loads(text) if text else {}
        except json.JSONDecodeError:
            return custom
        if not isinstance(data, dict):
            return custom
        for entry in data.get("health_words", []):
            try:
                custom.add_health_word(HealthWord(entry["name"], entry["breath_word"], entry["transition_word"]))
            except (BreathingError, KeyError, TypeError, AttributeError):
                pass
        for folder in data.get("folders", []):
            try:
                custom.add_folder(_parent(folder), folder.rpartition("/")[2])
            except (BreathingError, AttributeError):
                pass
        for entry in data.get("categories", []):
            try:
                custom.add_category(CustomCategory(**entry))
            except (BreathingError, TypeError, AttributeError):
                pass
        return custom


def _same_names(a: BreathingCategory, b_: BreathingCategory) -> bool:
    return (a.path, a.health_word, a.kind, a.in_out_after_character) == (
        b_.path,
        b_.health_word,
        b_.kind,
        b_.in_out_after_character,
    )


# -- the project -----------------------------------------------------------------


def load_breathing_custom(project) -> BreathingCustom:
    return BreathingCustom.from_json(project.get_ext_state(EXT_STATE_SECTION, EXT_STATE_KEY))


def save_breathing_custom(project, custom: BreathingCustom) -> None:
    project.set_ext_state(EXT_STATE_SECTION, EXT_STATE_KEY, custom.to_json())
    if hasattr(project, "mark_dirty"):  # so Reaper asks to save: this only lives in the .rpp
        project.mark_dirty()


def read_breathing_custom_from_rpp(path) -> BreathingCustom:
    """Another project's added categories, read from its saved .rpp file."""
    from tnm_vofx.region_tool.settings import read_rpp_ext_state

    return BreathingCustom.from_json(read_rpp_ext_state(path, EXT_STATE_SECTION, EXT_STATE_KEY))


# -- renaming regions that already exist -------------------------------------------

_NUMBER = r"(?P<num>\d+[A-Za-z]*)"


def _renamed(old: BreathingCategory, new: BreathingCategory, name: str) -> str | None:
    """`name` as it would have been named in `new` (None if it isn't one of `old`'s regions)."""
    folder = old.path + "/"
    if not name.lower().startswith(folder.lower()):
        return None
    base = re.escape(f"{old.path}/vox_breath_{old.health_word}_{old.kind}_")
    if old.in_out_after_character:
        match = re.fullmatch(base + rf"(?P<char>.+)_(?P<dir>in|out)_{_NUMBER}", name, re.IGNORECASE)
        direction = match and match["dir"].lower()
    else:
        match = re.fullmatch(base + rf"(?P<word>Inhale|Exhale)_(?P<char>.+)_{_NUMBER}", name, re.IGNORECASE)
        direction = match and (b.IN if match["word"].lower() == "inhale" else b.OUT)
    if match:
        return f"{new.path}/{new.stem(match['char'], direction)}{match['num']}"
    return new.path + "/" + name[len(folder) :]  # not a file name we recognise: just move the folder


def region_renames(
    changes: list[tuple[BreathingCategory, BreathingCategory]], names: list[str]
) -> dict[str, str]:
    """{current name: new name} for the regions these category changes affect."""
    renames = {}
    for name in names:
        for old, new in changes:
            renamed = _renamed(old, new, name)
            if renamed is not None:
                if renamed != name:
                    renames[name] = renamed
                break
    return renames
