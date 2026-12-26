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
            .replace({"": np.nan, "None": np.nan, "nan": np.nan, "-": np.nan, "—": np.nan})
        )
        return pd.to_numeric(cleaned, errors="coerce")
    return pd.to_numeric(pd.Series(series), errors="coerce")


def _find_col(cols, tokens):
    for c in cols:
        name = str(c).lower()
        if any(t in name for t in tokens):
            return c
    return None


def _iter_detail_tables(value, prefix="Company data"):
    if isinstance(value, pd.DataFrame):
        if not value.empty:
            yield prefix, value.copy()
    elif isinstance(value, dict):
        for key, child in value.items():
            yield from _iter_detail_tables(
                child, f"{prefix} · {str(key).replace('_', ' ').title()}"
            )
    elif isinstance(value, (list, tuple)) and value:
        try:
            frame = pd.DataFrame(value)
            if not frame.empty:
                yield prefix, frame
        except Exception:
            return


CAT_TOKENS = {
    "director": ["director", "sponsor"],
    "govt": ["govt", "government"],
    "institute": ["institute", "institution"],
    "foreign": ["foreign"],
    "public": ["public", "general"],
}


def _classify_category(text):
    s = str(text).lower()
    for key, tokens in CAT_TOKENS.items():
        if any(t in s for t in tokens):
            return key
    return None


def extract_shareholding_changes(frame):
    """Supports both wide format (category columns + date rows) and long format."""
    if not isinstance(frame, pd.DataFrame) or frame.empty:
        return None

    # Try wide format first
    col_map = {}
    for key, tokens in CAT_TOKENS.items():
        col = _find_col(frame.columns, tokens)
        if col is not None:
            col_map[key] = col

    date_col = None
    for c in frame.columns:
        if "date" in str(c).lower() or "period" in str(c).lower():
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

    if col_map and date_col is not None:
        df = frame.copy()
        df[date_col] = pd.to_datetime(df[date_col], errors="coerce", dayfirst=True)
        df = df.dropna(subset=[date_col]).sort_values(date_col)
        if len(df) >= 2:
            latest, prev = df.iloc[-1], df.iloc[-2]
            result = {
                "latest_date": latest[date_col],
                "prev_date": prev[date_col],
                "changes": {},
                "latest_values": {},
            }
            for key, col in col_map.items():
                lv = _to_num(pd.Series([latest[col]])).iloc[0]
                pv = _to_num(pd.Series([prev[col]])).iloc[0]
                if pd.notna(lv) and pd.notna(pv):
                    result["changes"][key] = float(lv - pv)
                    result["latest_values"][key] = float(lv)
            if result["changes"]:
                return result

    # Try long format: category column + latest/previous value columns
    cat_col = _find_col(frame.columns, ["category", "holder", "shareholding", "type", "group"])
    latest_col = _find_col(frame.columns, ["latest", "current", "present", "recent"])
    prev_col = _find_col(frame.columns, ["previous", "prev", "prior", "earlier"])

    if cat_col and latest_col and prev_col:
        result = {"latest_date": "Latest period", "prev_date": "Previous period", "changes": {}, "latest_values": {}}
        for _, r in frame.iterrows():
            key = _classify_category(r[cat_col])
            if not key:
                continue
            lv = _to_num(pd.Series([r[latest_col]])).iloc[0]
            pv = _to_num(pd.Series([r[prev_col]])).iloc[0]
            if pd.notna(lv) and pd.notna(pv):
                result["changes"][key] = float(lv - pv)
                result["latest_values"][key] = float(lv)
        if result["changes"]:
            return result

    return None


def find_shareholding_changes(details):
    for _name, frame in _iter_detail_tables(details):
        res = extract_shareholding_changes(frame)
        if res:
            return res
    return None
