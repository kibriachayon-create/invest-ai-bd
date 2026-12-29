from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import streamlit as st

DHAKA = ZoneInfo("Asia/Dhaka")


@st.cache_resource
def bd_functions():
    try:
        from bdshare import (
            get_current_trade_data,
            get_last_trade_price_data,
            get_current_trading_code,
            get_historical_data,
            get_market_status,
            get_market_info,
            get_latest_pe,
            get_company_details,
            get_news,
        )

        return {
            "get_current_trade_data": get_current_trade_data,
            "get_last_trade_price_data": get_last_trade_price_data,
            "get_current_trading_code": get_current_trading_code,
            "get_historical_data": get_historical_data,
            "get_market_status": get_market_status,
            "get_market_info": get_market_info,
            "get_latest_pe": get_latest_pe,
            "get_company_details": get_company_details,
            "get_news": get_news,
        }, None
    except Exception as exc:
        return {}, f"{type(exc).__name__}: {exc}"


def as_frame(x):
    if isinstance(x, pd.DataFrame):
        return x.copy()
    if isinstance(x, dict):
        return pd.DataFrame(x)
    if isinstance(x, (list, tuple)):
        return pd.DataFrame(x)
    return pd.DataFrame()


def norm_cols(df):
    df = as_frame(df)
    if df.empty:
        return df
    df.columns = [
        str(c).strip().lower().replace(" ", "_").replace(".", "")
        for c in df.columns
    ]
    return df


def norm_prices(raw):
    df = norm_cols(raw)
    if df.empty:
        return pd.DataFrame(columns=["symbol", "ltp"])

    aliases = {
        "trading_code": "symbol",
        "code": "symbol",
        "last_trade_price": "ltp",
        "last_price": "ltp",
        "last_traded_price": "ltp",
        "last": "ltp",
        "total_trade": "trade",
        "total_value": "value",
        "total_volume": "volume",
    }
    df = df.rename(columns={k: v for k, v in aliases.items() if k in df.columns})

    if "symbol" not in df.columns:
        df = df.reset_index()
        df = norm_cols(df)

    if "symbol" not in df.columns:
        cols = [c for c in df.columns if "symbol" in c or "code" in c]
        if cols:
            df = df.rename(columns={cols[0]: "symbol"})

    if "ltp" not in df.columns:
        for c in ("close", "price", "trade_price"):
            if c in df.columns:
                df["ltp"] = df[c]
                break

    if "symbol" not in df.columns:
        return pd.DataFrame(columns=["symbol", "ltp"])

    df["symbol"] = df["symbol"].astype(str).str.upper().str.strip()

    if "ltp" not in df.columns:
        df["ltp"] = np.nan

    df["ltp"] = pd.to_numeric(
        df["ltp"].astype(str).str.replace(",", "", regex=False),
        errors="coerce",
    )

    for c in ["high", "low", "close", "ycp", "change", "trade", "value", "volume"]:
        if c in df.columns:
            df[c] = pd.to_numeric(
                df[c].astype(str).str.replace(",", "", regex=False),
                errors="coerce",
            )

    return df.drop_duplicates("symbol", keep="last")


@st.cache_data(ttl=60, show_spinner=False)
def get_market_snapshot():
    fns, err = bd_functions()
    if err:
        return pd.DataFrame(), "Unavailable", pd.DataFrame(), err

    def call(name):
        try:
            return fns[name]()
        except Exception:
            return None

    main = norm_prices(call("get_current_trade_data"))
    backup = norm_prices(call("get_last_trade_price_data"))
    status = call("get_market_status")
    info = as_frame(call("get_market_info"))

    if main.empty and not backup.empty:
        prices = backup.copy()
        prices["price_source"] = "Fallback (unverified)"
    elif not main.empty:
        prices = main.copy()
        prices["price_source"] = "Current trade feed"
        if not backup.empty:
            prices = prices.merge(
                backup[["symbol", "ltp"]].rename(columns={"ltp": "backup_ltp"}),
                on="symbol",
                how="left",
            )
    else:
        prices = pd.DataFrame(columns=["symbol", "ltp", "price_source"])

    return prices, str(status) if status is not None else "Unavailable", info, None


@st.cache_data(ttl=21600, show_spinner=False)
def get_history(symbol, days=550):
    fns, err = bd_functions()
    if err:
        return pd.DataFrame(), err

    end = datetime.now(DHAKA).date()
    start = end - timedelta(days=days)

    try:
        raw = fns["get_historical_data"](start.isoformat(), end.isoformat(), symbol)
    except Exception as exc:
        return pd.DataFrame(), f"{type(exc).__name__}: {exc}"

    df = as_frame(raw)
    if df.empty:
        return df, None

    df = norm_cols(df)
    if "date" not in df.columns:
        df = df.reset_index()
        df = norm_cols(df)

    date_col = next(
        (c for c in ["date", "datetime", "trading_date", "trade_date"] if c in df.columns),
        None,
    )
    if not date_col:
        return pd.DataFrame(), "Historical date column missing"

    df["date"] = pd.to_datetime(df[date_col], errors="coerce", dayfirst=True)

    for c in ["close", "high", "low", "open", "volume"]:
        if c in df.columns:
            df[c] = pd.to_numeric(
                df[c].astype(str).str.replace(",", "", regex=False),
                errors="coerce",
            )

    if "close" not in df.columns:
        c = next((x for x in ["ltp", "price"] if x in df.columns), None)
        if c:
            df["close"] = pd.to_numeric(df[c], errors="coerce")

    df = df.dropna(subset=["date", "close"]).sort_values("date").drop_duplicates("date")
    return df, None


def add_indicators(df):
    """Single shared daily technical-indicator implementation used across pages."""
    x = df.copy()
    if x.empty or "close" not in x:
        return x
    close = pd.to_numeric(x["close"], errors="coerce")
    x["close"] = close
    x["sma_20"] = close.rolling(20, min_periods=20).mean()
    x["sma_50"] = close.rolling(50, min_periods=50).mean()
    x["ema_20"] = close.ewm(span=20, adjust=False, min_periods=20).mean()
    x["ema_50"] = close.ewm(span=50, adjust=False, min_periods=50).mean()
    x["ema_200"] = close.ewm(span=200, adjust=False, min_periods=200).mean()

    delta = close.diff()
    gain = delta.clip(lower=0).rolling(14, min_periods=14).mean()
    loss = -delta.clip(upper=0).rolling(14, min_periods=14).mean()
    rs = gain / loss.replace(0, np.nan)
    rsi = 100 - (100 / (1 + rs))
    rsi = rsi.mask((loss == 0) & (gain > 0), 100)
    rsi = rsi.mask((loss == 0) & (gain == 0), 50)
    x["rsi"] = rsi

    fast = close.ewm(span=12, adjust=False).mean()
    slow = close.ewm(span=26, adjust=False).mean()
    x["macd"] = fast - slow
    x["macd_signal"] = x["macd"].ewm(span=9, adjust=False).mean()
    x["macd_hist"] = x["macd"] - x["macd_signal"]

    x["bb_mid"] = close.rolling(20, min_periods=20).mean()
    rolling_std = close.rolling(20, min_periods=20).std()
    x["bb_upper"] = x["bb_mid"] + 2 * rolling_std
    x["bb_lower"] = x["bb_mid"] - 2 * rolling_std

    high = pd.to_numeric(x.get("high", close), errors="coerce")
    low = pd.to_numeric(x.get("low", close), errors="coerce")
    previous = close.shift(1)
    true_range = pd.concat([(high-low).abs(), (high-previous).abs(), (low-previous).abs()], axis=1).max(axis=1)
    x["atr_14"] = true_range.rolling(14, min_periods=14).mean()

    lowest = low.rolling(14, min_periods=14).min()
    highest = high.rolling(14, min_periods=14).max()
    spread = (highest - lowest).replace(0, np.nan)
    x["stoch_k"] = 100 * (close - lowest) / spread
    x["stoch_d"] = x["stoch_k"].rolling(3, min_periods=3).mean()

    volume = pd.to_numeric(x.get("volume", pd.Series(np.nan, index=x.index)), errors="coerce")
    x["volume_sma_20"] = volume.rolling(20, min_periods=10).mean()
    x["volume_ratio"] = volume / x["volume_sma_20"].replace(0, np.nan)
    direction = np.sign(close.diff()).fillna(0)
    x["obv"] = (direction * volume.fillna(0)).cumsum()

    for period in (1, 5, 20):
        x[f"return_{period}"] = close.pct_change(period) * 100
    x["volatility_20"] = close.pct_change().rolling(20, min_periods=20).std() * np.sqrt(252) * 100
    return x


def secret(name, default=""):
    try:
        return st.secrets.get(name, default) or default
    except Exception:
        return default


def apply_black_theme():
    st.markdown(
        """
<style>
.stApp {
    background-color: #0b0f19 !important;
    color: #e6edf3 !important;
}
[data-testid="stHeader"] {
    background-color: #0b0f19 !important;
}
[data-testid="stSidebar"] {
    background-color: #111827 !important;
}
section[data-testid="stSidebar"] * {
    color: #e6edf3 !important;
}
div[data-testid="stMetric"],
.stAlert,
div[data-testid="stExpander"] {
    background-color: #161b22 !important;
    border: 1px solid #30363d !important;
    border-radius: 10px !important;
}
[data-testid="stDataFrame"] {
    background-color: #0d1117 !important;
}
.stButton > button {
    background-color: #1f6feb !important;
    color: white !important;
    border-radius: 8px !important;
    border: 1px solid #388bfd !important;
}
h1, h2, h3, h4 {
    color: #ffffff !important;
}
</style>
""",
        unsafe_allow_html=True,
    )


try:
    apply_black_theme()
except Exception:
    pass
