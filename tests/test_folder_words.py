"""Folder words: categories containing a listed word get their own region folder."""

import pytest

import tnm_vofx.region_tool.settings as settings_module
from tnm_vofx.region_tool.reaper_actions import (
    DEFAULT_FOLDER_WORDS,
    category_prefix,
    region_names,
)
from tnm_vofx.region_tool.settings import (
    clean_folder_words,
    load_folder_words,
    save_folder_words,
)


@pytest.mark.parametrize(
    ("category", "words", "expected"),
    [
        ("HeavyVaultExit", ["Mantle", "Vault"], "Vault/HeavyExit"),  # any listed word works like Mantle
        ("heavy_VAULT_exit", ["Vault"], "Vault/heavy_exit"),  # any capitalization; folder spelled as listed
        ("MantleVaultExit", ["Mantle", "Vault"], "Mantle/VaultExit"),  # first in the list wins
        ("MantleVaultExit", ["Vault", "Mantle"], "Vault/MantleExit"),  # ...so order matters
        ("HeavyMantleExit", [], "HeavyMantleExit"),  # empty list: plain category
        ("HeavyMantleExit", ["  ", "Mantle"], "Mantle/HeavyExit"),  # blank entries ignored
        ("ClimbUp", ["Climb"], "Climb/Up"),
    ],
)
def test_folder_words(category, words, expected):
    assert category_prefix(category, words) == expected


@pytest.mark.parametrize(
    ("category", "expected"),
    [
        ("HeavyMantleExit", "Mantle/HeavyExit"),  # Mantle is listed before Heavy and Exit
        ("LightAttack", "Light/Attack"),
        ("ExtraLightHit", "ExtraLight/Hit"),  # ExtraLight is listed before Light
        ("JumpLandHeavy", "JumpLand/Heavy"),  # JumpLand before Jump, and before Heavy
        ("MeleeAttackExit_Heavy", "MeleeAttackExit/Heavy"),
        ("Taunt", "Taunt"),  # no listed word: plain category
    ],
)
def test_default_list(category, expected):
    assert category_prefix(category) == expected


def test_region_names_with_a_custom_list():
    assert region_names("Bob", "HeavyVaultExit", ["A"], 2, ["Vault"]) == [
        "Vault/HeavyExit/A",
        "Vault/HeavyExit/MISSING_Bob_HeavyVaultExit_1",
    ]


def test_clean_folder_words():
    assert clean_folder_words([" Mantle ", "", "Vault", "mantle", "a/b", "Climb"]) == ["Mantle", "Vault", "Climb"]


@pytest.fixture
def app_data(tmp_path, monkeypatch):
    monkeypatch.setattr(settings_module, "app_data_dir", lambda: tmp_path)
    return tmp_path


def test_list_defaults_to_the_built_in_words_until_saved(app_data):
    assert load_folder_words() == list(DEFAULT_FOLDER_WORDS)
    assert load_folder_words()[:3] == ["BodyFall", "Build", "BulletHitReact"]


def test_saved_list_round_trips_in_order(app_data):
    save_folder_words(["Vault", "Mantle", "Climb"])
    assert load_folder_words() == ["Vault", "Mantle", "Climb"]


def test_an_emptied_list_stays_empty(app_data):
    save_folder_words([])
    assert load_folder_words() == []


def test_corrupt_file_falls_back_to_default(app_data):
    (app_data / settings_module.FOLDER_WORDS_FILENAME).write_text("not json", encoding="utf-8")
    assert load_folder_words() == list(DEFAULT_FOLDER_WORDS)


def test_settings_dialog_edits_the_list(app_data, qtbot, monkeypatch):
    import tnm_vofx.region_tool.gui.ingestion_dialog as dialog_module

    def no_reaper():
        raise dialog_module.ReaperUnavailableError("offline")

    monkeypatch.setattr(dialog_module, "current_project", no_reaper)
    monkeypatch.setattr(dialog_module, "load_global_settings", dialog_module.ProjectSettings)
    save_folder_words(["Mantle"])
    dialog = dialog_module.IngestionDialog()
    qtbot.addWidget(dialog)
    assert dialog.folder_words() == ["Mantle"]

    dialog.new_word_field.setText("Vault")
    dialog._add_folder_word()
    # Message boxes would wait for a click; record them instead.
    shown = []
    for kind in ("information", "warning", "critical"):
        monkeypatch.setattr(dialog_module.QMessageBox, kind, lambda *a, _k=kind, **kw: shown.append(_k))
    dialog.new_word_field.setText("vault")  # duplicate, ignoring case: not added
    dialog._add_folder_word()
    assert dialog.folder_words() == ["Mantle", "Vault"]

    dialog._move_folder_word(-1)  # "Vault" is selected after adding: move it to the top
    assert dialog.folder_words() == ["Vault", "Mantle"]

    dialog.folder_words_list.setCurrentRow(1)
    dialog._remove_folder_word()
    assert dialog.folder_words() == ["Vault"]

    dialog._on_save()  # saves the list even though no spreadsheet is loaded
    assert load_folder_words() == ["Vault"]
    assert shown == ["information", "warning"]  # duplicate notice, then "pick a spreadsheet first"


def test_restore_defaults_refills_the_list_and_saves_on_save(app_data, qtbot, monkeypatch):
    import tnm_vofx.region_tool.gui.ingestion_dialog as dialog_module

    def no_reaper():
        raise dialog_module.ReaperUnavailableError("offline")

    monkeypatch.setattr(dialog_module, "current_project", no_reaper)
    monkeypatch.setattr(dialog_module, "load_global_settings", dialog_module.ProjectSettings)
    save_folder_words(["Vault"])
    dialog = dialog_module.IngestionDialog()
    qtbot.addWidget(dialog)
    for kind in ("information", "warning", "critical"):
        monkeypatch.setattr(dialog_module.QMessageBox, kind, lambda *a, **kw: None)

    monkeypatch.setattr(dialog_module.QMessageBox, "question", lambda *a, **kw: dialog_module.QMessageBox.StandardButton.No)
    dialog._restore_default_folder_words()
    assert dialog.folder_words() == ["Vault"]  # declined: unchanged

    monkeypatch.setattr(dialog_module.QMessageBox, "question", lambda *a, **kw: dialog_module.QMessageBox.StandardButton.Yes)
    dialog._restore_default_folder_words()
    assert dialog.folder_words() == list(DEFAULT_FOLDER_WORDS)
    assert load_folder_words() == ["Vault"]  # not saved yet
    dialog._on_save()
    assert load_folder_words() == list(DEFAULT_FOLDER_WORDS)
