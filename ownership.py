# ownership.py
import re
import numpy as np
import pandas as pd


def _to_num(val):
    if val is None:
        return np.nan
    if isinstance(val, (int, float, np.number)):
        return float(val)
    s = str(val).strip().replace(",", "").replace("%", "")
    if s in ("", "-", "—", "--", "N/A", "n/a", "None", "nan", "NaN", "Unchg", "unchanged"):
        return 0.0 if "unchg" in str(val).lower() else np.nan
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    m = re.search(r"-?\d+(?:\.\d+)?", s)
    if not m:
        return np.nan
    num = float(m.group(0))
    return -num if neg else num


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


def _norm_name(col):
    return re.sub(r"[^a-z0-9]+", " ", str(col).lower()).strip()


CATEGORY_TOKENS = {
    "director": ["director", "sponsor", "promoter", "insider"],
    "govt": ["govt", "government", "gov"],
    "institute": ["institute", "institution", "institutional", "bank", "merchant"],
    "foreign": ["foreign", "nrb", "non resident"],
    "public": ["public", "general", "other"],
}


def _match_category(name):
    n = _norm_name(name)
    for cat, toks in CATEGORY_TOKENS.items():
        if any(t in n for t in toks):
            return cat
    return None


def _is_change_col(name):
    n = _norm_name(name)
    return any(t in n for t in ("change", "delta", "diff", "movement", "increase", "decrease"))


def _parse_date_series(series):
    return pd.to_datetime(series, errors="coerce", dayfirst=True)


def _extract_from_wide_or_long(frame):
    if not isinstance(frame, pd.DataFrame) or frame.empty:
        return None

    df = frame.copy()
    df.columns = [str(c).strip() for c in df.columns]

    # 1) Look for explicit category columns & explicit change columns
    cat_cols = {}
    chg_cols = {}
    date_cols = []

    for c in df.columns:
        cat = _match_category(c)
        if cat:
            if _is_change_col(c):
                chg_cols.setdefault(cat, c)
            else:
                cat_cols.setdefault(cat, c)
        # detect date column
        cl = str(c).lower()
        if "date" in cl or "as on" in cl or "period" in cl:
            date_cols.append(c)

    # 2) Case: wide format where columns themselves are dates (e.g. 30-Nov-26, 30-Jun-26)
    if not cat_cols:
        parsed_date_cols = []
        for c in df.columns:
            if any(t in str(c).lower() for t in ("category", "particular", "shareholder", "holder", "type", "class")):
                continue
            # try parse column header as date
            try:
                dt = pd.to_datetime(c, errors="coerce", dayfirst=True)
                if pd.notna(dt):
                    parsed_date_cols.append((dt, c))
            except Exception:
                pass

        if parsed_date_cols:
            parsed_date_cols.sort(key=lambda x: x[0])
            # find category column in rows
            row_cat_col = next(
                (c for c in df.columns if any(t in str(c).lower() for t in ("category", "particular", "shareholder", "holder", "type", "class"))),
                df.columns[0],
            )
            latest_dt, latest_col = parsed_date_cols[-1]
            prev_dt, prev_col = parsed_date_cols[-2] if len(parsed_date_cols) >= 2 else (latest_dt, latest_col)

            changes = {}
            latest_values = {}
            for _, row in df.iterrows():
                cat = _match_category(row[row_cat_col])
                if not cat:
                    continue
                lv = _to_num(row[latest_col])
                pv = _to_num(row[prev_col])
                if pd.notna(lv):
                    latest_values[cat] = float(lv)
                    if len(parsed_date_cols) >= 2 and pd.notna(pv):
                        changes[cat] = float(lv - pv)
                    else:
                        changes[cat] = 0.0
            if latest_values:
                return {
                    "latest_date": latest_dt,
                    "prev_date": prev_dt,
                    "changes": changes,
                    "latest_values": latest_values,
                    "exact_changes": len(parsed_date_cols) >= 2,
                }

    # 3) Case: category columns exist
    if cat_cols:
        # find date col
        date_col = next((c for c in date_cols if c in df.columns), None)
        if date_col is None:
            for c in df.columns:
                parsed = _parse_date_series(df[c])
                if parsed.notna().sum() >= 1:
                    date_col = c
                    break

        latest_values = {}
        changes = {}
        latest_date = None
        prev_date = None

        if date_col:
            work = df.copy()
            work["_dt"] = _parse_date_series(work[date_col])
            work = work.dropna(subset=["_dt"]).sort_values("_dt")
            if not work.empty:
                latest_row = work.iloc[-1]
                prev_row = work.iloc[-2] if len(work) >= 2 else None
                latest_date = latest_row["_dt"]
                prev_date = prev_row["_dt"] if prev_row is not None else latest_date

                for cat, col in cat_cols.items():
                    lv = _to_num(latest_row[col])
                    if pd.isna(lv):
                        continue
                    latest_values[cat] = float(lv)
                    if cat in chg_cols:
                        cv = _to_num(latest_row[chg_cols[cat]])
                        changes[cat] = float(cv) if pd.notna(cv) else 0.0
                    elif prev_row is not None:
                        pv = _to_num(prev_row[col])
                        changes[cat] = float(lv - pv) if pd.notna(pv) else 0.0
                    else:
                        changes[cat] = 0.0
        else:
            # single snapshot
            latest_row = df.iloc[-1]
            latest_date = pd.Timestamp.today().normalize()
            prev_date = latest_date
            for cat, col in cat_cols.items():
                lv = _to_num(latest_row[col])
                if pd.notna(lv):
                    latest_values[cat] = float(lv)
                    if cat in chg_cols:
                        cv = _to_num(latest_row[chg_cols[cat]])
                        changes[cat] = float(cv) if pd.notna(cv) else 0.0
                    else:
                        changes[cat] = 0.0

        if latest_values:
            return {
                "latest_date": latest_date,
                "prev_date": prev_date,
                "changes": changes,
                "latest_values": latest_values,
                "exact_changes": prev_date != latest_date or bool(chg_cols),
            }

    return None


def _extract_from_dict(obj):
    """Handle flat/nested dicts with shareholding percentages."""
    if not isinstance(obj, dict):
        return None
    flat = {}

    def walk(d, prefix=""):
        for k, v in d.items():
            name = f"{prefix} {k}".strip()
            if isinstance(v, dict):
                walk(v, name)
            elif not isinstance(v, (list, tuple, pd.DataFrame)):
                flat[name] = v

    walk(obj)

    latest_values = {}
    changes = {}
    for k, v in flat.items():
        cat = _match_category(k)
        if not cat:
            continue
        val = _to_num(v)
        if pd.isna(val):
            continue
        if _is_change_col(k):
            changes[cat] = float(val)
        else:
            latest_values.setdefault(cat, float(val))

    if latest_values:
        for cat in latest_values:
            changes.setdefault(cat, 0.0)
        today_ts = pd.Timestamp.today().normalize()
        return {
            "latest_date": today_ts,
            "prev_date": today_ts,
            "changes": changes,
            "latest_values": latest_values,
            "exact_changes": any(v != 0 for v in changes.values()),
        }
    return None


def extract_shareholding_changes(frame):
    try:
        res = _extract_from_wide_or_long(frame)
        if res:
            return res
    except Exception:
        pass
    return None


def find_shareholding_changes(details):
    # 1) try tables first
    for _name, frame in _iter_detail_tables(details):
        res = extract_shareholding_changes(frame)
        if res:
            return res
    # 2) fallback: dict scan
    if isinstance(details, dict):
        # prefer shareholding-like subdicts
        for k, v in details.items():
            if any(t in str(k).lower() for t in ("share", "holding", "ownership", "sponsor", "director")):
                res = _extract_from_dict(v if isinstance(v, dict) else {k: v})
                if res:
                    return res
        res = _extract_from_dict(details)
        if res:
            return res
    return None


def scan_symbol_ownership(symbol, details):
    """Return an auditable ownership-change record only when comparable periods exist."""
    result = find_shareholding_changes(details)
    if not result or not result.get("exact_changes"):
        return None
    changes = result.get("changes") or {}
    latest = result.get("latest_values") or {}
    if not changes:
        return None
    categories = {
        "director": "Director",
        "government": "Govt",
        "govt": "Govt",
        "institute": "Institute",
        "institution": "Institute",
        "foreign": "Foreign",
        "public": "Public",
    }
    normalized = {}
    for key, value in changes.items():
        k = str(key).lower()
        for token, label in categories.items():
            if token in k:
                normalized[label] = _to_num(value)
                break
    # Require at least one explicitly comparable core category.
    core = [k for k in ("Director", "Govt", "Institute", "Foreign") if k in normalized and pd.notna(normalized[k])]
    if not core:
        return None
    positive = [k for k in core if normalized[k] > 0]
    latest_norm = {}
    for key, value in latest.items():
        k = str(key).lower()
        for token, label in categories.items():
            if token in k:
                latest_norm[label] = _to_num(value)
                break
    latest_date = result.get("latest_date")
    previous_date = result.get("prev_date")
    return {
        "Symbol": str(symbol).upper(),
        "Latest date": str(latest_date.date() if hasattr(latest_date, "date") else latest_date or ""),
        "Previous date": str(previous_date.date() if hasattr(previous_date, "date") else previous_date or ""),
        "Director change": normalized.get("Director"),
        "Govt change": normalized.get("Govt"),
        "Institute change": normalized.get("Institute"),
        "Foreign change": normalized.get("Foreign"),
        "Public change": normalized.get("Public"),
        "Director latest %": latest_norm.get("Director"),
        "Govt latest %": latest_norm.get("Govt"),
        "Institute latest %": latest_norm.get("Institute"),
        "Foreign latest %": latest_norm.get("Foreign"),
        "Public latest %": latest_norm.get("Public"),
        "Positive core categories": ", ".join(positive),
        "Core positive count": len(positive),
        "_sort_score": sum(max(float(normalized[k]), 0.0) for k in core),
    }
