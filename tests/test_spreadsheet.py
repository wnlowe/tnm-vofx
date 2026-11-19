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
