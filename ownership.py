# ownership.py
import pandas as pd
import numpy as np


def _to_num(series):
    if isinstance(series, pd.Series):
        cleaned = (
            series.astype(str)
            .str.replace(",", "", regex=False)
            .str.replace("%", "", regex=False)
            .str.strip()
            .replace({"": np.nan, "None": np.nan, "nan": np.nan, "-": np.nan})
        )
        return pd.to_numeric(cleaned, errors="coerce")
    return pd.to_numeric(pd.Series(series), errors="coerce")


def _find_col(cols, tokens):
    for c in cols:
        name = str(c).lower()
        if any(t in name for t in tokens):
            return c
    return None


def extract_shareholding_changes(frame):
    """
    Given a DataFrame from company details, try to parse a DSE shareholding
    pattern table with multiple dates and compute the change between the
    latest two dates for: director, govt, institute, foreign, public.

    Returns a dict or None if not a shareholding table.
    """
    if not isinstance(frame, pd.DataFrame) or frame.empty:
        return None

    cat_tokens = {
        "director": ["director", "sponsor"],
        "govt": ["govt", "government"],
        "institute": ["institute", "institution"],
        "foreign": ["foreign"],
        "public": ["public", "general"],
    }

    col_map = {}
    for key, tokens in cat_tokens.items():
        col = _find_col(frame.columns, tokens)
        if col is not None:
            col_map[key] = col

    if not col_map:
        return None

    # Find date column
    date_col = None
    for c in frame.columns:
        if "date" in str(c).lower():
            date_col = c
            break
    if date_col is None and isinstance(frame.index, pd.DatetimeIndex):
        frame = frame.reset_index()
        date_col = frame.columns[0]
    if date_col is None:
        for c in frame.columns:
            parsed = pd.to_datetime(frame[c], errors="coerce", dayfirst=True)
            if parsed.notna().sum() >= 2:
                date_col = c
                break
    if date_col is None:
        return None

    df = frame.copy()
    df[date_col] = pd.to_datetime(df[date_col], errors="coerce", dayfirst=True)
    df = df.dropna(subset=[date_col]).sort_values(date_col)
    if len(df) < 2:
        return None

    latest = df.iloc[-1]
    prev = df.iloc[-2]

    result = {
        "latest_date": latest[date_col],
        "prev_date": prev[date_col],
        "changes": {},
        "latest_values": {},
    }

    for key, col in col_map.items():
        latest_val = _to_num(pd.Series([latest[col]])).iloc[0]
        prev_val = _to_num(pd.Series([prev[col]])).iloc[0]
        if pd.notna(latest_val) and pd.notna(prev_val):
            result["changes"][key] = float(latest_val - prev_val)
            result["latest_values"][key] = float(latest_val)

    if not result["changes"]:
        return None
    return result


def find_shareholding_changes(details):
    """
    Walk all DataFrames inside the company-details dict and return the first
    valid shareholding change result.
    """
    from app import iter_detail_tables  # local import to avoid circularity

    for _name, frame in iter_detail_tables(details):
        res = extract_shareholding_changes(frame)
        if res:
            return res
    return None
