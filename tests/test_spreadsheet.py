import pandas as pd

from tnm_vofx.region_tool.spreadsheet import filter_exact, unique_values


def make_df():
    return pd.DataFrame(
        {
            "Char": ["Hero", "Hero", "Hero", "Villain", "Hero"],
            "Cat": ["LightAttack", "LightAttack", "HeavyAttack", "LightAttack", "LightAttack"],
            "ID": ["DLG_001", "DLG_002", "DLG_003", "DLG_004", "DLG_005"],
        }
    )


def test_unique_values_preserves_first_seen_order():
    df = make_df()
    assert unique_values(df, "Cat") == ["LightAttack", "HeavyAttack"]


def test_filter_exact_preserves_row_order_and_matches_both_columns():
    df = make_df()
    result = filter_exact(
        df,
        character_col="Char",
        category_col="Cat",
        dlgid_col="ID",
        character="Hero",
        category="LightAttack",
    )
    assert result == ["DLG_001", "DLG_002", "DLG_005"]


def test_filter_exact_no_match_returns_empty():
    df = make_df()
    result = filter_exact(
        df,
        character_col="Char",
        category_col="Cat",
        dlgid_col="ID",
        character="Villain",
        category="HeavyAttack",
    )
    assert result == []


# --- choosing a sheet ---------------------------------------------------------

import pytest

from tnm_vofx.region_tool.spreadsheet import load_sheet, sheet_names


@pytest.fixture
def workbook(tmp_path):
    """Two sheets with the same columns; only the chosen one may be read."""
    from openpyxl import Workbook

    wb = Workbook()
    first = wb.active
    first.title = "Old Script"
    first.append(["Char", "Cat", "ID"])
    first.append(["Hero", "LightAttack", "OLD_001"])
    second = wb.create_sheet("Session 2")
    second.append(["Char", "Cat", "ID"])
    for row in (
        ["Hero", "LightAttack", "DLG_001"],
        ["Villain", "LightAttack", "DLG_002"],
        ["Hero", "HeavyMantleExit", "DLG_003"],
        ["Hero", "LightAttack", "DLG_004"],  # scattered: same combo further down
    ):
        second.append(row)
    path = tmp_path / "script.xlsx"
    wb.save(path)
    return path


def test_sheet_names_in_workbook_order(workbook):
    assert sheet_names(workbook) == ["Old Script", "Session 2"]


def test_only_the_chosen_sheet_is_read(workbook):
    df = load_sheet(workbook, "Session 2")
    ids = filter_exact(
        df, character_col="Char", category_col="Cat", dlgid_col="ID", character="Hero", category="LightAttack"
    )
    assert ids == ["DLG_001", "DLG_004"]  # scattered rows, in sheet order; nothing from "Old Script"


def test_no_sheet_saved_means_first_sheet(workbook):
    assert list(load_sheet(workbook)["ID"]) == ["OLD_001"]


def test_missing_sheet_explains_what_to_do(workbook):
    with pytest.raises(ValueError, match="Configure Spreadsheet"):
        load_sheet(workbook, "Renamed Sheet")


def test_csv_has_no_sheets(tmp_path):
    path = tmp_path / "script.csv"
    path.write_text("Char,Cat,ID\nHero,LightAttack,DLG_001\n", encoding="utf-8")
    assert sheet_names(path) == []
    assert list(load_sheet(path)["ID"]) == ["DLG_001"]
