"""Explainable DSE financial-advisor calculations for INVEST-AI BD.

This module deliberately does not generate price forecasts. Trade levels are
risk-management scenarios derived from recent price/volatility and are not
assurances that a target or stop will execute.
"""
from __future__ import annotations

import math
import re
from typing import Any

import numpy as np
import pandas as pd


def _num(value: Any) -> float:
    if value is None:
        return float("nan")
    if isinstance(value, str):
        value = value.replace(",", "").replace("%", "").strip()
    try:
        return float(value)
    except (TypeError, ValueError):
        return float("nan")


def _flatten(value: Any, prefix: str = "") -> dict[str, Any]:
    """Flatten provider detail payload without inventing absent values."""
    out: dict[str, Any] = {}
    if isinstance(value, pd.DataFrame):
        if not value.empty:
            return _flatten(value.iloc[0].to_dict(), prefix)
    elif isinstance(value, dict):
        for key, item in value.items():
            name = f"{prefix} {key}".strip()
            if isinstance(item, (dict, pd.DataFrame)):
                out.update(_flatten(item, name))
            elif isinstance(item, list):
                if item and isinstance(item[0], dict):
                    # Company-detail responses often use list-of-dicts tables.
                    out.update(_flatten(item[0], name))
                elif item:
                    out[name] = ", ".join(map(str, item[:10]))
            elif item is not None and str(item).strip():
                out[name] = item
    return out


def _find_metric(flat: dict[str, Any], patterns: list[str]) -> float:
    for key, value in flat.items():
        k = re.sub(r"[^a-z0-9]+", " ", key.lower()).strip()
        if any(re.search(pattern, k) for pattern in patterns):
            val = _num(value)
            if np.isfinite(val):
                return val
    return float("nan")


def extract_fundamentals(details: Any, pe_data: Any = None, symbol: str | None = None) -> dict[str, float]:
    flat = _flatten(details)
    # Never use the first row of a market-wide P/E table for another symbol.
    if pe_data is not None and symbol:
        frame = pe_data.copy() if isinstance(pe_data, pd.DataFrame) else pd.DataFrame(pe_data)
        if not frame.empty:
            frame.columns = [str(c).strip().lower().replace(" ", "_") for c in frame.columns]
            symbol_col = next((c for c in frame.columns if c in ("symbol", "trading_code", "code", "tradingcode")), None)
            if symbol_col:
                matched = frame[frame[symbol_col].astype(str).str.upper().str.strip().eq(str(symbol).upper().strip())]
                if len(matched) == 1:
                    flat.update(_flatten(matched.iloc[0].to_dict(), "pe"))
            elif len(frame) == 1:
                flat.update(_flatten(frame.iloc[0].to_dict(), "pe"))
    return {
        "eps": _find_metric(flat, [r"\beps\b", r"earnings per share"]),
        "pe": _find_metric(flat, [r"\bp e\b", r"price earnings", r"price earning"]),
        "nav": _find_metric(flat, [r"\bnav\b", r"net asset value per share"]),
        "roe": _find_metric(flat, [r"\broe\b", r"return on equity"]),
        "roa": _find_metric(flat, [r"\broa\b", r"return on assets"]),
        "debt_equity": _find_metric(flat, [r"debt equity", r"debt to equity"]),
        "operating_cash_flow": _find_metric(flat, [r"operating cash flow", r"cash flow from operating"]),
        "revenue_growth": _find_metric(flat, [r"revenue growth", r"sales growth"]),
        "profit_growth": _find_metric(flat, [r"net profit growth", r"profit growth", r"earnings growth"]),
        "dividend": _find_metric(flat, [r"cash dividend", r"dividend yield", r"dividend percentage"]),
    }


def score_long_term(fundamentals: dict[str, float]) -> dict[str, Any]:
    """Conservative 100-point fundamental score; missing fields excluded and shown."""
    f = fundamentals
    parts: dict[str, tuple[float, float, str]] = {}

    def add(name: str, value: float, weight: float, points: float, note: str):
        if np.isfinite(value):
            parts[name] = (points, weight, note)

    add("EPS positive", f["eps"], 12, 12 if f["eps"] > 0 else 0,
        "EPS is positive" if f["eps"] > 0 else "EPS is negative")
    add("P/E valuation", f["pe"], 12,
        12 if 0 < f["pe"] <= 12 else 9 if f["pe"] <= 18 and f["pe"] > 0 else 5 if f["pe"] <= 25 and f["pe"] > 0 else 0,
        "P/E is within the scoring range" if 0 < f["pe"] <= 25 else "P/E is high or invalid")
    add("NAV", f["nav"], 8, 8 if f["nav"] > 0 else 0, "Positive NAV" if f["nav"] > 0 else "Non-positive NAV")
    add("ROE", f["roe"], 12, 12 if f["roe"] >= 15 else 8 if f["roe"] >= 10 else 4 if f["roe"] > 0 else 0,
        "ROE is strong" if f["roe"] >= 15 else "ROE is moderate or weak")
    add("ROA", f["roa"], 8, 8 if f["roa"] >= 5 else 5 if f["roa"] >= 2 else 2 if f["roa"] > 0 else 0,
        "ROA is positive" if f["roa"] > 0 else "ROA is weak or negative")
    add("Debt/equity", f["debt_equity"], 10,
        10 if f["debt_equity"] <= 0.5 else 7 if f["debt_equity"] <= 1 else 3 if f["debt_equity"] <= 2 else 0,
        "Leverage appears manageable" if f["debt_equity"] <= 1 else "Leverage needs review")
    add("Operating cash flow", f["operating_cash_flow"], 10,
        10 if f["operating_cash_flow"] > 0 else 0,
        "Operating cash flow is positive" if f["operating_cash_flow"] > 0 else "Operating cash flow is negative")
    add("Revenue growth", f["revenue_growth"], 8,
        8 if f["revenue_growth"] >= 10 else 5 if f["revenue_growth"] > 0 else 0,
        "Revenue growth is positive" if f["revenue_growth"] > 0 else "Revenue growth is flat/negative")
    add("Profit growth", f["profit_growth"], 10,
        10 if f["profit_growth"] >= 10 else 6 if f["profit_growth"] > 0 else 0,
        "Profit growth is positive" if f["profit_growth"] > 0 else "Profit growth is flat/negative")
    add("Dividend", f["dividend"], 10,
        10 if f["dividend"] >= 10 else 7 if f["dividend"] >= 5 else 4 if f["dividend"] > 0 else 0,
        "Dividend record/value is positive" if f["dividend"] > 0 else "No positive dividend field identified")

    weight_available = sum(x[1] for x in parts.values())
    score = round(100 * sum(x[0] for x in parts.values()) / weight_available, 1) if weight_available else None
    missing = [name for name, key in [
        ("EPS", "eps"), ("P/E", "pe"), ("NAV", "nav"), ("ROE", "roe"),
        ("ROA", "roa"), ("Debt/equity", "debt_equity"),
        ("Operating cash flow", "operating_cash_flow"),
        ("Revenue growth", "revenue_growth"), ("Profit growth", "profit_growth"),
        ("Dividend", "dividend")
    ] if not np.isfinite(f[key])]
    rating = "Insufficient data" if score is None or weight_available < 70 else (
        "Strong fundamentals" if score >= 80 else "Positive fundamentals" if score >= 65
        else "Mixed fundamentals" if score >= 50 else "Weak fundamentals")
    reasons = [x[2] for x in parts.values()]
    return {"score": score, "rating": rating, "coverage": round(weight_available),
            "missing": missing, "reasons": reasons, "scored_fields": parts}


def score_short_term(history: pd.DataFrame) -> dict[str, Any] | None:
    if history is None or history.empty or "close" not in history:
        return None
    df = history.copy()
    from common import add_indicators
    df = add_indicators(df)
    if "date" in df.columns:
        df = df.sort_values("date")
    else:
        df = df.sort_index()
    close = pd.to_numeric(df["close"], errors="coerce")
    if close.notna().sum() < 55:
        return None
    row = df.iloc[-1]
    price = _num(row.get("close"))
    rsi = _num(row.get("RSI14", row.get("rsi")))
    macd = _num(row.get("MACD", row.get("macd")))
    signal = _num(row.get("MACD_Signal", row.get("macd_signal")))
    sma20 = _num(row.get("SMA20", row.get("sma_20")))
    sma50 = _num(row.get("SMA50", row.get("sma_50")))
    ema20 = _num(row.get("EMA20", row.get("ema_20")))
    ema50 = _num(row.get("EMA50", row.get("ema_50")))
    vol = _num(row.get("volume"))
    vol_avg = pd.to_numeric(df.get("volume", pd.Series(dtype=float)), errors="coerce").tail(20).mean()
    vol_ratio = vol / vol_avg if np.isfinite(vol) and np.isfinite(vol_avg) and vol_avg > 0 else float("nan")

    components: dict[str, tuple[float, float, str]] = {}
    if np.isfinite(rsi):
        pts = 12 if 45 <= rsi <= 65 else 8 if 35 <= rsi < 45 or 65 < rsi <= 72 else 3 if rsi < 35 else 2
        components["RSI"] = (pts, 15, f"RSI {rsi:.1f}: {'balanced momentum' if 45 <= rsi <= 65 else 'momentum requires caution'}")
    if np.isfinite(macd) and np.isfinite(signal):
        pts = 15 if macd > signal and macd > 0 else 10 if macd > signal else 4 if macd > 0 else 0
        components["MACD"] = (pts, 15, "MACD is above signal" if macd > signal else "MACD is below signal")
    if np.isfinite(price) and np.isfinite(sma20):
        components["SMA20"] = (12 if price > sma20 else 2, 12, "Price above SMA20" if price > sma20 else "Price below SMA20")
    if np.isfinite(price) and np.isfinite(sma50):
        components["SMA50"] = (12 if price > sma50 else 2, 12, "Price above SMA50" if price > sma50 else "Price below SMA50")
    if np.isfinite(price) and np.isfinite(ema20) and np.isfinite(ema50):
        components["EMA trend"] = (14 if price > ema20 > ema50 else 7 if price > ema20 else 1, 14,
                                    "EMA trend is positive" if price > ema20 > ema50 else "EMA trend is mixed/negative")
    if np.isfinite(vol_ratio):
        components["Volume"] = (12 if vol_ratio >= 1.5 else 9 if vol_ratio >= 1 else 4, 12,
                                 f"Volume is {vol_ratio:.2f}x its 20-session average")
    if len(close.dropna()) >= 21:
        ret20 = (close.iloc[-1] / close.iloc[-21] - 1) * 100
        components["20-session momentum"] = (10 if ret20 > 3 else 7 if ret20 > 0 else 1, 10,
                                              f"20-session return {ret20:.2f}%")
    else:
        ret20 = float("nan")
    if not components:
        return None
    available = sum(v[1] for v in components.values())
    score = round(sum(v[0] for v in components.values()) / available * 100, 1)

    # Risk levels use recent ATR-like range and swing support, not AI guesses.
    high = pd.to_numeric(df.get("high", close), errors="coerce")
    low = pd.to_numeric(df.get("low", close), errors="coerce")
    prev_close = close.shift(1)
    tr = pd.concat([(high - low).abs(), (high - prev_close).abs(), (low - prev_close).abs()], axis=1).max(axis=1)
    atr = tr.tail(14).mean()
    if not np.isfinite(atr) or atr <= 0:
        atr = close.pct_change().tail(20).std() * price if price > 0 else float("nan")
    support = low.tail(20).min() if low.notna().any() else price * 0.95
    resistance = high.tail(20).max() if high.notna().any() else price * 1.05
    stop = min(price - 1.5 * atr, support * 0.985) if np.isfinite(atr) and np.isfinite(support) else price * 0.94
    if not np.isfinite(stop) or stop <= 0 or stop >= price:
        stop = price * 0.94
    entry_low = min(price, max(stop * 1.01, price - 0.5 * atr if np.isfinite(atr) else price * 0.99))
    entry_high = max(price, entry_low)
    risk = entry_high - stop
    target1 = max(resistance, entry_high + 2 * risk) if np.isfinite(resistance) else entry_high + 2 * risk
    target2 = max(target1 * 1.03, entry_high + 3 * risk)
    action = "BUY candidate" if score >= 72 and price > stop else "WAIT" if score >= 55 else "AVOID / REVIEW"
    reasons = [x[2] for x in components.values()]
    warnings = []
    if not np.isfinite(vol_ratio): warnings.append("Volume data unavailable; accumulation cannot be confirmed.")
    if not np.isfinite(rsi): warnings.append("RSI data unavailable.")
    if price <= 0: warnings.append("Invalid price; no plan can be produced.")
    rr = (target1 - entry_high) / risk if risk > 0 else float("nan")
    return {"score": score, "action": action, "price": price, "entry_low": entry_low,
            "entry_high": entry_high, "stop": stop, "target1": target1, "target2": target2,
            "risk_reward": rr, "rsi": rsi, "volume_ratio": vol_ratio, "atr": atr,
            "support_20": support, "resistance_20": resistance, "return_20": ret20,
            "reasons": reasons, "warnings": warnings, "coverage": round(available)}


def position_size(capital: float, entry: float, stop: float, risk_pct: float = 1.0) -> dict[str, float]:
    if capital <= 0 or entry <= 0 or stop <= 0 or stop >= entry:
        return {"risk_budget": 0.0, "quantity": 0, "position_value": 0.0, "loss_at_stop": 0.0}
    risk_budget = capital * risk_pct / 100
    per_share_risk = entry - stop
    qty_by_risk = math.floor(risk_budget / per_share_risk)
    qty_by_capital = math.floor(capital / entry)
    qty = max(0, min(qty_by_risk, qty_by_capital))
    return {"risk_budget": risk_budget, "quantity": qty,
            "position_value": qty * entry, "loss_at_stop": qty * per_share_risk}
