"""Spreadsheet ingestion: load the Character/Category/DLGID sheet and query it.

Row order from the source file is always preserved -- never sorted or grouped --
because the DLGID-assignment rule depends on the original top-to-bottom order of
matching rows.
"""

from pathlib import Path

import pandas as pd


def load_sheet(path: str | Path) -> pd.DataFrame:
    path = Path(path)
    if path.suffix.lower() == ".csv":
        return pd.read_csv(path, dtype=str, keep_default_na=False)
    return pd.read_excel(path, dtype=str, engine="openpyxl", keep_default_na=False)


def column_names(df: pd.DataFrame) -> list[str]:
    return list(df.columns)


def unique_values(df: pd.DataFrame, column: str) -> list[str]:
    """Unique, order-preserving, non-empty values from a column (for autocomplete candidates)."""
    seen: dict[str, None] = {}
    for value in df[column]:
        value = str(value).strip()
        if value and value not in seen:
            seen[value] = None
    return list(seen)


def filter_exact(
    df: pd.DataFrame,
    *,
    character_col: str,
    category_col: str,
    dlgid_col: str,
    character: str,
    category: str,
) -> list[str]:
    """DLGID values for rows matching Character+Category EXACTLY, in original row order.

    Matching is exact/case-sensitive here by design -- fuzzy matching is only
    used to help the user *pick* a Character/Category value from the dialog;
    once picked, the stored spreadsheet value is used as the exact filter key.
    """
    mask = (df[character_col].str.strip() == character.strip()) & (
        df[category_col].str.strip() == category.strip()
    )
    matched = df.loc[mask, dlgid_col]
    return [value.strip() for value in matched if str(value).strip()]
