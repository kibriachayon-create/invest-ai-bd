"""Deterministic, coverage-aware scoring for INVEST-AI BD.

Scores are research screens, not forecasts. Ownership is deliberately not scored
until comparable point-in-time ownership coverage is validated.
"""
from __future__ import annotations

import re
from typing import Any

import numpy as np
import pandas as pd


def _number(value: Any) -> float:
    if value is None:
        return np.nan
    if isinstance(value, str):
        value = value.strip().replace(",", "").replace("%", "")
    try:
        return float(value)
    except (TypeError, ValueError):
        return np.nan


def _flat(value: Any, prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    if isinstance(value, pd.DataFrame):
        if not value.empty:
            return _flat(value.iloc[0].to_dict(), prefix)
    elif isinstance(value, dict):
        for key, item in value.items():
            name = f"{prefix} {key}".strip()
            if isinstance(item, (dict, pd.DataFrame)):
                out.update(_flat(item, name))
            elif isinstance(item, list) and item and isinstance(item[0], dict):
                out.update(_flat(item[0], name))
            elif item is not None and str(item).strip():
                out[name] = item
    return out


def _metric(flat: dict[str, Any], patterns: list[str]) -> float:
    for key, value in flat.items():
        clean = re.sub(r"[^a-z0-9]+", " ", str(key).lower()).strip()
        if any(re.search(p, clean) for p in patterns):
            result = _number(value)
            if np.isfinite(result):
                return result
    return np.nan


def match_pe_row(pe_data: Any, symbol: str) -> dict[str, Any]:
    """Return only a P/E record explicitly matched to symbol; never use row 1 as fallback."""
    if pe_data is None:
        return {}
    frame = pe_data.copy() if isinstance(pe_data, pd.DataFrame) else pd.DataFrame(pe_data)
    if frame.empty:
        return {}
    frame.columns = [str(c).strip().lower().replace(" ", "_") for c in frame.columns]
    symbol_col = next((c for c in frame.columns if c in ("symbol", "trading_code", "code", "tradingcode")), None)
    if symbol_col is None:
        return {}
    hit = frame[frame[symbol_col].astype(str).str.upper().str.strip().eq(str(symbol).upper().strip())]
    if len(hit) != 1:
        return {}
    return hit.iloc[0].to_dict()


def extract_fundamentals(details: Any, pe_data: Any, symbol: str) -> dict[str, float]:
    flat = _flat(details)
    pe_row = match_pe_row(pe_data, symbol)
    flat.update({f"pe {k}": v for k, v in pe_row.items()})
    return {
        "eps": _metric(flat, [r"\beps\b", r"earnings per share"]),
        "pe": _metric(flat, [r"\bp e\b", r"\bpe\b", r"price earnings", r"price earning"]),
        "nav": _metric(flat, [r"\bnav\b", r"net asset value per share"]),
        "roe": _metric(flat, [r"\broe\b", r"return on equity"]),
        "roa": _metric(flat, [r"\broa\b", r"return on assets"]),
        "debt_equity": _metric(flat, [r"debt equity", r"debt to equity"]),
        "operating_cash_flow": _metric(flat, [r"operating cash flow", r"cash flow from operating"]),
        "revenue_growth": _metric(flat, [r"revenue growth", r"sales growth"]),
        "profit_growth": _metric(flat, [r"net profit growth", r"profit growth", r"earnings growth"]),
        "dividend": _metric(flat, [r"dividend yield", r"cash dividend percentage", r"dividend percentage"]),
    }


def score_fundamentals(f: dict[str, float]) -> dict[str, Any]:
    weights = {
        "eps": 12, "pe": 12, "nav": 8, "roe": 12, "roa": 8,
        "debt_equity": 10, "operating_cash_flow": 10,
        "revenue_growth": 8, "profit_growth": 10, "dividend": 10,
    }
    points: dict[str, float] = {}
    notes: list[str] = []
    for key, weight in weights.items():
        value = _number(f.get(key))
        if not np.isfinite(value):
            continue
        if key == "eps":
            pts = weight if value > 0 else 0
        elif key == "pe":
            pts = 12 if 0 < value <= 12 else 9 if value <= 18 and value > 0 else 5 if value <= 25 and value > 0 else 0
        elif key == "nav":
            pts = weight if value > 0 else 0
        elif key == "roe":
            pts = 12 if value >= 15 else 8 if value >= 10 else 4 if value > 0 else 0
        elif key == "roa":
            pts = 8 if value >= 5 else 5 if value >= 2 else 2 if value > 0 else 0
        elif key == "debt_equity":
            # Negative leverage is not interpreted as excellent: it is ambiguous
            # (often negative equity) and is excluded from scored coverage.
            if value < 0:
                continue
            pts = 10 if value <= .5 else 7 if value <= 1 else 3 if value <= 2 else 0
        elif key == "operating_cash_flow":
            pts = weight if value > 0 else 0
        elif key in ("revenue_growth", "profit_growth"):
            pts = weight if value >= 10 else weight * .6 if value > 0 else 0
        else:
            # Dividend field must be a percentage. Provider semantics are not
            # assumed when the field cannot be identified unambiguously.
            pts = 10 if value >= 10 else 7 if value >= 5 else 4 if value > 0 else 0
        points[key] = pts
        notes.append(f"{key}: {value:g}")
    coverage = round(sum(weights[k] for k in points))
    score = round(sum(points.values()) / coverage * 100, 1) if coverage else None
    missing = [k for k in weights if k not in points]
    return {
        "score": score, "coverage": coverage, "missing": missing,
        "eligible_coverage": coverage >= 70 and score is not None and _number(f.get("eps")) > 0,
        "notes": notes,
    }


def score_technicals(history: pd.DataFrame) -> dict[str, Any]:
    if history is None or history.empty or "close" not in history:
        return {"score": None, "coverage": 0, "eligible": False, "missing": ["history"]}
    df = history.copy()
    if "date" in df:
        df = df.sort_values("date")
    close = pd.to_numeric(df["close"], errors="coerce")
    df = df.loc[close.notna() & close.gt(0)].copy()
    close = pd.to_numeric(df["close"], errors="coerce")
    if len(df) < 55:
        return {"score": None, "coverage": 0, "eligible": False, "missing": ["55+ observations required"]}
    sma20, sma50 = close.rolling(20).mean(), close.rolling(50).mean()
    ema20, ema50 = close.ewm(span=20, adjust=False).mean(), close.ewm(span=50, adjust=False).mean()
    delta = close.diff()
    gain, loss = delta.clip(lower=0).rolling(14).mean(), -delta.clip(upper=0).rolling(14).mean()
    rs = gain / loss.replace(0, np.nan)
    rsi = 100 - 100 / (1 + rs)
    macd = close.ewm(span=12, adjust=False).mean() - close.ewm(span=26, adjust=False).mean()
    signal = macd.ewm(span=9, adjust=False).mean()
    vol = pd.to_numeric(df.get("volume", pd.Series(np.nan, index=df.index)), errors="coerce")
    vol_avg = vol.tail(20).mean()
    vol_ratio = vol.iloc[-1] / vol_avg if np.isfinite(vol_avg) and vol_avg > 0 else np.nan
    ret20 = (close.iloc[-1] / close.iloc[-21] - 1) * 100
    row = {
        "rsi": float(rsi.iloc[-1]) if np.isfinite(rsi.iloc[-1]) else np.nan,
        "macd": float(macd.iloc[-1]), "macd_signal": float(signal.iloc[-1]),
        "sma20": float(sma20.iloc[-1]), "sma50": float(sma50.iloc[-1]),
        "ema20": float(ema20.iloc[-1]), "ema50": float(ema50.iloc[-1]),
        "volume_ratio": float(vol_ratio) if np.isfinite(vol_ratio) else np.nan,
        "return_20": float(ret20), "history_rows": len(df),
        "history_date": pd.to_datetime(df["date"].iloc[-1]).date().isoformat() if "date" in df else None,
    }
    parts = []
    if np.isfinite(row["rsi"]):
        v=row["rsi"]; parts.append((15, 15 if 45<=v<=65 else 10 if 35<=v<45 or 65<v<=75 else 4 if v<35 else 2))
    if np.isfinite(row["macd"]) and np.isfinite(row["macd_signal"]):
        parts.append((15, 15 if row["macd"]>row["macd_signal"] and row["macd"]>0 else 10 if row["macd"]>row["macd_signal"] else 4 if row["macd"]>0 else 0))
    for key, weight in [("sma20",12),("sma50",12)]:
        if np.isfinite(row[key]): parts.append((weight, weight if close.iloc[-1]>row[key] else 2))
    if np.isfinite(row["ema20"]) and np.isfinite(row["ema50"]):
        parts.append((14,14 if close.iloc[-1]>row["ema20"]>row["ema50"] else 7 if close.iloc[-1]>row["ema20"] else 1))
    if np.isfinite(row["volume_ratio"]): parts.append((12,12 if row["volume_ratio"]>=1.5 else 9 if row["volume_ratio"]>=1 else 4))
    parts.append((10,10 if ret20>3 else 7 if ret20>0 else 1))
    available=sum(w for w,_ in parts)
    score=round(sum(p for _,p in parts)/available*100,1) if available else None
    if "date" not in df:
        latest_date = None
        stale = True
    else:
        parsed_dates = pd.to_datetime(df["date"], errors="coerce").dropna()
        latest_date = parsed_dates.max().date() if not parsed_dates.empty else None
        age_days = (pd.Timestamp.now(tz="Asia/Dhaka").date() - latest_date).days if latest_date else None
        stale = latest_date is None or age_days is None or age_days < 0 or age_days > 5
    return {**row,"score":score,"coverage":round(available/90*100),"eligible":bool(score is not None and not stale),"stale":stale,"missing":(["valid history date"] if latest_date is None else [])}


def score_liquidity(history: pd.DataFrame) -> dict[str, Any]:
    if history is None or history.empty or "close" not in history:
        return {"score": None, "median_value_bdt_proxy": None, "eligible": False}
    df=history.tail(20).copy()
    close=pd.to_numeric(df["close"],errors="coerce")
    volume=pd.to_numeric(df.get("volume",pd.Series(np.nan,index=df.index)),errors="coerce")
    # Price x shares is a BDT proxy; provider's reported value unit is not assumed.
    values=(close*volume).replace([np.inf,-np.inf],np.nan).dropna()
    if len(values)<5:
        return {"score": None,"median_value_bdt_proxy":None,"eligible":False}
    median=float(values.median())
    # Log-scaled score prevents very large caps from dominating the shortlist.
    score=float(np.clip((np.log10(max(median,1))-4)*20,0,100))
    return {"score":round(score,1),"median_value_bdt_proxy":round(median,2),"eligible":True}


def calculate_candidate(symbol: str, company: str, history: pd.DataFrame,
                        fundamentals: dict[str,float], current_price: float,
                        price_source: str = "Current trade feed") -> dict[str, Any]:
    f=score_fundamentals(fundamentals)
    t=score_technicals(history)
    l=score_liquidity(history)
    price_ok=np.isfinite(_number(current_price)) and _number(current_price)>0 and price_source=="Current trade feed"
    eligible=bool(f["eligible_coverage"] and t["eligible"] and l["eligible"] and price_ok)
    if eligible:
        combined=round(f["score"]*.55+t["score"]*.30+l["score"]*.15,2)
    else:
        combined=None
    reasons=[]
    if not f["eligible_coverage"]: reasons.append(f"Fundamental coverage {f['coverage']}% below 70% or EPS not positive")
    if not t["eligible"]: reasons.append("Technical history insufficient or stale")
    if not l["eligible"]: reasons.append("Insufficient liquidity evidence")
    if not price_ok: reasons.append("No verified current-feed price")
    return {
        "symbol":symbol,"company":company or symbol,"price":_number(current_price),
        "price_source":price_source,"fundamental_score":f["score"],"fundamental_coverage":f["coverage"],"fundamental_eligible":f["eligible_coverage"],
        "technical_score":t.get("score"),"technical_coverage":t.get("coverage"),"technical_eligible":t.get("eligible",False),
        "liquidity_score":l.get("score"),"median_value_bdt_proxy":l.get("median_value_bdt_proxy"),
        "combined_score":combined,"eligible":eligible,"exclusion_reasons":reasons,
        "missing_fundamentals":f["missing"],"technical":t,"fundamentals":fundamentals,
        "data_confidence":"High" if eligible and f["coverage"]>=80 and t.get("coverage",0)>=80 else "Review",
    }


def rank_candidates(rows: list[dict[str, Any]]) -> pd.DataFrame:
    frame=pd.DataFrame(rows)
    if frame.empty: return frame
    frame=frame[frame["eligible"] & frame["combined_score"].notna()].copy()
    if frame.empty: return frame
    frame=frame.sort_values(["combined_score","fundamental_coverage","liquidity_score","symbol"],
                            ascending=[False,False,False,True],kind="mergesort").reset_index(drop=True)
    frame.insert(0,"rank",np.arange(1,len(frame)+1))
    return frame
