import json
import re
import math
import hmac
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from concurrent.futures import ThreadPoolExecutor, wait

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
import ta

import db
import stock_helpers

db.init_db()

DHAKA = ZoneInfo("Asia/Dhaka")


def now_dhaka():
    return datetime.now(DHAKA)


def today_dhaka():
    return now_dhaka().date()


APP_VERSION = "5.2.1"
HISTORY_DAYS = 550
SEASONALITY_DAYS = 1700
FRESHNESS_DAYS = 5

st.set_page_config(
    page_title="INVEST-AI BD",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown("""
<style>
:root {
  --bg: #000000; --panel: #0a0a0a; --panel-2: #111111;
  --line: #1f1f1f; --text: #f3f4f6; --muted: #9ca3af;
  --green: #16c784; --red: #ea3943; --blue: #60a5fa;
}
.stApp { background: #000000 !important; color: var(--text); }
[data-testid="stHeader"] { background: #000000 !important; border-bottom: 1px solid #1f1f1f; }
[data-testid="stSidebar"] { background: #050505 !important; border-right: 1px solid #1f1f1f; }
section[data-testid="stSidebar"] * { color: #e5e7eb !important; }
.block-container { max-width: 1600px; padding-top: 1.2rem; padding-bottom: 3rem; }
.ia-hero {
  border: 1px solid #1f1f1f; border-radius: 14px; padding: 1.15rem 1.4rem;
  background: linear-gradient(135deg, #0a0a0a 0%, #0f0f0f 60%, #070707 100%);
  margin: 0.2rem 0 1rem 0;
}
.ia-kicker { color: #60a5fa; letter-spacing: 0.18em; font-size: 0.68rem; font-weight: 700; text-transform: uppercase; }
.ia-title { color: #ffffff; font-size: clamp(1.55rem, 2.8vw, 2.2rem); font-weight: 800; letter-spacing: -0.03em; line-height: 1.1; margin: 0.3rem 0; }
.ia-subtitle { color: #9ca3af; font-size: 0.88rem; }
.ia-pill {
  display: inline-block; border: 1px solid #262626; color: #d1d5db;
  border-radius: 99px; padding: 0.25rem 0.65rem; font-size: 0.68rem;
  letter-spacing: 0.06em; text-transform: uppercase; background: #0d0d0d;
}
[data-testid="stMetric"] {
  background: #0a0a0a !important; border: 1px solid #1f1f1f !important;
  padding: 0.8rem 0.95rem !important; border-radius: 12px !important;
}
[data-testid="stMetricLabel"] { color: #9ca3af !important; font-size: 0.76rem !important; }
[data-testid="stMetricValue"] { color: #ffffff !important; font-weight: 750 !important; }
.stTabs [data-baseweb="tab-list"] { gap: 0.35rem; border-bottom: 1px solid #1f1f1f; }
.stTabs [data-baseweb="tab"] { background: #0a0a0a; border-radius: 8px 8px 0 0; padding: 0.5rem 0.9rem; color: #9ca3af; }
.stTabs [aria-selected="true"] { color: #60a5fa !important; border-bottom: 2px solid #60a5fa !important; }
[data-testid="stExpander"] { border: 1px solid #1f1f1f; border-radius: 10px; background: #0a0a0a; }
.stButton > button, .stDownloadButton > button {
  border-radius: 8px; border: 1px solid #2a2a2a; background: #111111; color: #f3f4f6; font-weight: 600;
}
.stButton > button:hover, .stDownloadButton > button:hover { border-color: #3b82f6; color: #ffffff; }
.stButton > button[kind="primary"] { background: #1d4ed8; border-color: #2563eb; color: #ffffff; }
[data-testid="stDataFrame"] { border: 1px solid #1f1f1f; border-radius: 10px; overflow: hidden; background: #0a0a0a; }
hr { border-color: #1f1f1f; }
h1, h2, h3, h4 { letter-spacing: -0.02em; color: #ffffff; }
</style>
<div class="ia-hero">
  <div class="ia-kicker">Bangladesh Equity Intelligence · DSE Research Terminal</div>
  <div class="ia-title">INVEST-AI <span style="color:#16c784">BD</span></div>
  <div style="display:flex;gap:.6rem;align-items:center;flex-wrap:wrap;margin-top:.5rem">
    <span class="ia-pill">Black Terminal Edition</span>
    <span class="ia-subtitle">Market Heatmap · Sector Analytics · Technical Research · Persistent AI Advice</span>
  </div>
</div>
""", unsafe_allow_html=True)

st.caption(f"Version {APP_VERSION} · Bangladesh equity research · For research and education; not a buy/sell instruction.")
px.defaults.template = "plotly_dark"


def _secret_value(name, default=""):
    try:
        value = st.secrets.get(name, default)
        return str(value).strip() if value is not None else default
    except Exception:
        return default


def _read_app_secret(name):
    return _secret_value(name, "")


def to_number(series):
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


def normalize_columns(df):
    if not isinstance(df, pd.DataFrame):
        return pd.DataFrame()
    out = df.copy()
    out.columns = [str(c).strip().lower().replace(" ", "_").replace(".", "") for c in out.columns]
    return out


def safe_call(function_name, *args, **kwargs):
    fn = BD_FUNCTIONS.get(function_name)
    if fn is None:
        return None, f"BDShare function unavailable: {function_name}"
    try:
        result = fn(*args, **kwargs)
        if isinstance(result, pd.DataFrame):
            return result.copy(), None
        return result, None
    except Exception as exc:
        return None, f"{function_name}: {type(exc).__name__}: {exc}"


def as_frame(value):
    if isinstance(value, pd.DataFrame):
        return value.copy()
    if isinstance(value, dict):
        try:
            return pd.DataFrame(value)
        except Exception:
            return pd.DataFrame([value])
    if isinstance(value, (list, tuple)):
        try:
            return pd.DataFrame(value)
        except Exception:
            return pd.DataFrame()
    return pd.DataFrame()


def normalize_live_prices(df):
    df = normalize_columns(as_frame(df))
    if df.empty:
        return pd.DataFrame(columns=["symbol", "ltp"])
    aliases = {
        "trading_code": "symbol", "code": "symbol",
        "last_trade_price": "ltp", "last_price": "ltp",
        "last_traded_price": "ltp", "last": "ltp",
        "total_trade": "trade", "total_value": "value", "total_volume": "volume",
    }
    df = df.rename(columns={k: v for k, v in aliases.items() if k in df.columns})
    if "symbol" not in df.columns:
        df = df.reset_index()
        df = normalize_columns(df)
        if "symbol" not in df.columns:
            possible = [c for c in df.columns if "symbol" in c or "code" in c]
            if possible:
                df = df.rename(columns={possible[0]: "symbol"})
    if "ltp" not in df.columns:
        for col in ["close", "price", "trade_price"]:
            if col in df.columns:
                df["ltp"] = df[col]
                break
    if "symbol" not in df.columns:
        return pd.DataFrame(columns=["symbol", "ltp"])
    df["symbol"] = df["symbol"].astype(str).str.strip().str.upper()
    if "ltp" not in df.columns:
        df["ltp"] = np.nan
    df["ltp"] = to_number(df["ltp"])
    for col in ["high", "low", "close", "ycp", "change", "trade", "value", "volume"]:
        if col in df.columns:
            df[col] = to_number(df[col])
    df = df[df["symbol"].ne("") & df["symbol"].ne("NAN")]
    return df.drop_duplicates("symbol", keep="last")


def combine_live_feeds(main_df, backup_df):
    main = normalize_live_prices(main_df)
    backup = normalize_live_prices(backup_df)
    if main.empty and backup.empty:
        return pd.DataFrame(columns=["symbol", "ltp", "price_source"])
    if main.empty:
        result = backup.copy()
        result["price_source"] = "Fallback (unverified)"
        return result
    if backup.empty:
        result = main.copy()
        result["price_source"] = np.where(result["ltp"].notna() & result["ltp"].gt(0), "Current trade feed", "Missing / invalid")
        return result
    result = main.merge(backup[["symbol", "ltp"]].rename(columns={"ltp": "fallback_ltp"}), on="symbol", how="outer")
    if "ltp" not in result.columns:
        result["ltp"] = np.nan
    main_is_valid = result["ltp"].notna() & result["ltp"].gt(0)
    fallback_is_valid = result["fallback_ltp"].notna() & result["fallback_ltp"].gt(0)
    result["price_source"] = np.select(
        [main_is_valid, ~main_is_valid & fallback_is_valid],
        ["Current trade feed", "Fallback (unverified)"],
        default="Missing / invalid",
    )
    result["ltp"] = result["ltp"].where(main_is_valid, result["fallback_ltp"])
    result = result.drop(columns=["fallback_ltp"], errors="ignore")
    return result.drop_duplicates("symbol", keep="last")


def normalize_history(raw, symbol):
    df = as_frame(raw)
    if df.empty:
        return pd.DataFrame()
    if isinstance(df.index, pd.DatetimeIndex) or str(df.index.name).lower() in {"date", "datetime", "trading_date"}:
        df = df.reset_index()
    df = normalize_columns(df)
    date_candidates = [c for c in ["date", "datetime", "trading_date", "trade_date", "timestamp"] if c in df.columns]
    if not date_candidates:
        for c in df.columns:
            if c.startswith("unnamed") or c == "index":
                parsed = pd.to_datetime(df[c], errors="coerce")
                if parsed.notna().sum() > 0:
                    df = df.rename(columns={c: "date"})
                    date_candidates = ["date"]
                    break
    if not date_candidates:
        return pd.DataFrame()
    df = df.rename(columns={date_candidates[0]: "date"})
    df["date"] = pd.to_datetime(df["date"], errors="coerce", dayfirst=True)
    df = df.dropna(subset=["date"]).copy()
    df["date"] = df["date"].dt.tz_localize(None).dt.normalize()
    aliases = {
        "trading_code": "symbol", "code": "symbol",
        "last_trade_price": "ltp", "last_price": "ltp",
        "total_trade": "trade", "total_value": "value", "total_volume": "volume",
    }
    df = df.rename(columns={k: v for k, v in aliases.items() if k in df.columns})
    for col in ["open", "high", "low", "close", "ltp", "ycp", "volume", "trade", "value"]:
        if col in df.columns:
            df[col] = to_number(df[col])
    if "close" not in df.columns:
        if "ltp" in df.columns:
            df["close"] = df["ltp"]
        else:
            return pd.DataFrame()
    if "volume" not in df.columns:
        df["volume"] = np.nan
    if "symbol" not in df.columns:
        df["symbol"] = symbol
    df["symbol"] = df["symbol"].astype(str).str.upper().str.strip()
    df = df[df["close"].notna() & df["close"].gt(0)]
    return df.sort_values("date").drop_duplicates("date", keep="last").reset_index(drop=True)


def calculate_technical_indicators(history):
    df = history.copy().sort_values("date").reset_index(drop=True)
    if len(df) < 2 or "close" not in df:
        return pd.DataFrame()
    close = df["close"].astype(float)
    df["SMA20"] = close.rolling(20, min_periods=20).mean()
    df["SMA50"] = close.rolling(50, min_periods=50).mean()
    df["EMA20"] = close.ewm(span=20, adjust=False, min_periods=20).mean()
    df["EMA50"] = close.ewm(span=50, adjust=False, min_periods=50).mean()
    try:
        df["RSI14"] = ta.momentum.RSIIndicator(close, window=14).rsi()
        macd = ta.trend.MACD(close)
        df["MACD"] = macd.macd()
        df["MACD_Signal"] = macd.macd_signal()
        df["MACD_Histogram"] = macd.macd_diff()
        bb = ta.volatility.BollingerBands(close, window=20, window_dev=2)
        df["BB_Upper"] = bb.bollinger_hband()
        df["BB_Middle"] = bb.bollinger_mavg()
        df["BB_Lower"] = bb.bollinger_lband()
    except Exception:
        delta = close.diff()
        gain = delta.clip(lower=0).rolling(14).mean()
        loss = -delta.clip(upper=0).rolling(14).mean()
        rs = gain / loss.replace(0, np.nan)
        df["RSI14"] = 100 - (100 / (1 + rs))
        ema12 = close.ewm(span=12, adjust=False).mean()
        ema26 = close.ewm(span=26, adjust=False).mean()
        df["MACD"] = ema12 - ema26
        df["MACD_Signal"] = df["MACD"].ewm(span=9, adjust=False).mean()
        df["MACD_Histogram"] = df["MACD"] - df["MACD_Signal"]
        mid = close.rolling(20).mean()
        sd = close.rolling(20).std()
        df["BB_Upper"] = mid + 2 * sd
        df["BB_Middle"] = mid
        df["BB_Lower"] = mid - 2 * sd
    if "volume" in df.columns:
        df["Volume_SMA20"] = df["volume"].rolling(20, min_periods=10).mean()
        df["Volume_Ratio"] = df["volume"] / df["Volume_SMA20"].replace(0, np.nan)
    else:
        df["Volume_SMA20"] = np.nan
        df["Volume_Ratio"] = np.nan
    df["Return_1D"] = close.pct_change() * 100
    df["Return_5D"] = close.pct_change(5) * 100
    df["Return_20D"] = close.pct_change(20) * 100
    df["Volatility_20D"] = close.pct_change().rolling(20).std() * np.sqrt(252) * 100
    return df


def score_stock(technical):
    if technical is None or technical.empty:
        return None
    row = technical.iloc[-1]
    close = row.get("close", np.nan)
    if pd.isna(close) or close <= 0:
        return None
    components = {}
    rsi = row.get("RSI14", np.nan)
    if pd.notna(rsi):
        components["rsi_score"] = 15 if 45 <= rsi <= 65 else (10 if 35 <= rsi < 45 or 65 < rsi <= 75 else (4 if rsi < 35 else 2))
    macd = row.get("MACD", np.nan)
    signal = row.get("MACD_Signal", np.nan)
    if pd.notna(macd) and pd.notna(signal):
        components["macd_score"] = 20 if macd > signal and macd > 0 else (14 if macd > signal else (6 if macd < signal and macd > 0 else 0))
    sma20, sma50 = row.get("SMA20", np.nan), row.get("SMA50", np.nan)
    if pd.notna(sma20):
        components["sma_score"] = 15 if close > sma20 else 3
    if pd.notna(sma50):
        components["sma50_score"] = 15 if close > sma50 else 3
    ema20, ema50 = row.get("EMA20", np.nan), row.get("EMA50", np.nan)
    if pd.notna(ema20) and pd.notna(ema50):
        components["ema_score"] = 15 if close > ema20 and ema20 > ema50 else (8 if close > ema20 else 2)
    vol_ratio = row.get("Volume_Ratio", np.nan)
    if pd.notna(vol_ratio):
        components["volume_score"] = 10 if vol_ratio >= 1.5 else (7 if vol_ratio >= 1 else 3)
    if not components:
        return None
    max_available = sum({"rsi_score": 15, "macd_score": 20, "sma_score": 15, "sma50_score": 15, "ema_score": 15, "volume_score": 10}[k] for k in components)
    raw_score = sum(components.values())
    score = round((raw_score / max_available) * 100, 1) if max_available else 0
    rating = "Strong Bullish" if score >= 80 else ("Bullish" if score >= 65 else ("Neutral" if score >= 50 else ("Bearish" if score >= 35 else "Strong Bearish")))
    return {
        "score": score, "rating": rating,
        "rsi_score": components.get("rsi_score", np.nan),
        "macd_score": components.get("macd_score", np.nan),
        "sma_score": components.get("sma_score", np.nan),
        "ema_score": components.get("ema_score", np.nan),
        "volume_score": components.get("volume_score", np.nan),
        "rsi": rsi, "macd": macd, "macd_signal": signal,
        "sma20": sma20, "sma50": sma50, "ema20": ema20, "ema50": ema50,
        "volume_ratio": vol_ratio, "latest_date": row.get("date"),
        "close": close, "return_5d": row.get("Return_5D", np.nan),
        "return_20d": row.get("Return_20D", np.nan), "volatility_20d": row.get("Volatility_20D", np.nan),
    }


def rule_based_comment(row):
    if row is None:
        return "Insufficient technical data."
    notes = []
    if pd.notna(row.get("RSI14")):
        rsi = row["RSI14"]
        notes.append("RSI indicates overbought momentum." if rsi >= 70 else ("RSI indicates oversold momentum." if rsi <= 30 else "RSI is neither overbought nor oversold."))
    if pd.notna(row.get("MACD")) and pd.notna(row.get("MACD_Signal")):
        notes.append("MACD is above its signal line." if row["MACD"] > row["MACD_Signal"] else "MACD is below its signal line.")
    if pd.notna(row.get("SMA20")):
        notes.append("Price is above SMA20." if row["close"] > row["SMA20"] else "Price is below SMA20.")
    if pd.notna(row.get("SMA50")):
        notes.append("Price is above SMA50." if row["close"] > row["SMA50"] else "Price is below SMA50.")
    return " ".join(notes) if notes else "Not enough indicator values for commentary."


try:
    import bdshare
    from bdshare import (
        get_current_trade_data, get_last_trade_price_data, get_current_trading_code,
        get_historical_data, get_market_status, get_market_info,
        get_latest_pe, get_company_details, get_news,
    )
    BD_FUNCTIONS = {
        "get_current_trade_data": get_current_trade_data,
        "get_last_trade_price_data": get_last_trade_price_data,
        "get_current_trading_code": get_current_trading_code,
        "get_historical_data": get_historical_data,
        "get_market_status": get_market_status,
        "get_market_info": get_market_info,
        "get_latest_pe": get_latest_pe,
        "get_company_details": get_company_details,
        "get_news": get_news,
    }
    BDSHARE_VERSION = getattr(bdshare, "__version__", "installed")
    BDSHARE_READY = True
    BDSHARE_IMPORT_ERROR = None
except Exception as exc:
    BD_FUNCTIONS = {}
    BDSHARE_VERSION = "not available"
    BDSHARE_READY = False
    BDSHARE_IMPORT_ERROR = str(exc)

with st.sidebar:
    st.header("Settings")
    st.caption(f"BDShare: {BDSHARE_VERSION}")
    display_limit = st.selectbox("Ranking rows to display", [25, 50, 100, 200, 364, "All"], index=1)
    min_value_lakh = st.number_input("Minimum traded value (BDT lakh)", min_value=0.0, max_value=10000.0, value=0.0, step=1.0)
    freshness_days = st.slider("Maximum historical-data age (calendar days)", 1, 15, FRESHNESS_DAYS)
    exclude_mutual_funds = st.checkbox("Exclude mutual funds (symbols ending MF)", value=True)
    run_analysis = st.button("Refresh market data", type="primary", use_container_width=True)

if not BDSHARE_READY:
    st.error(f"BDShare could not be imported: {BDSHARE_IMPORT_ERROR}")
    st.stop()


@st.cache_data(ttl=60, show_spinner=False)
def load_live_data():
    main, main_error = safe_call("get_current_trade_data")
    backup, backup_error = safe_call("get_last_trade_price_data")
    status, status_error = safe_call("get_market_status")
    market, market_error = safe_call("get_market_info")
    codes, codes_error = safe_call("get_current_trading_code")
    combined = combine_live_feeds(main, backup)
    return (
        combined, str(status) if status is not None else "Unavailable",
        as_frame(market), as_frame(codes),
        {"main": main_error, "backup": backup_error, "status": status_error, "market": market_error, "codes": codes_error, "main_rows": len(as_frame(main)), "backup_rows": len(as_frame(backup))},
    )


@st.cache_data(ttl=60 * 60 * 6, show_spinner=False)
def load_history(symbol, start_str, end_str):
    raw, error = safe_call("get_historical_data", start_str, end_str, symbol)
    if error:
        return pd.DataFrame(), error
    return normalize_history(raw, symbol), None


@st.cache_data(ttl=60 * 60, show_spinner=False)
def load_pe_data():
    data, error = safe_call("get_latest_pe")
    return as_frame(data), error


@st.cache_data(ttl=60 * 30, show_spinner=False)
def load_company_details(symbol):
    data, error = safe_call("get_company_details", symbol)
    return data, error


@st.cache_data(ttl=60 * 10, show_spinner=False)
def load_news():
    data, error = safe_call("get_news")
    return as_frame(data), error


if run_analysis:
    st.cache_data.clear()

with st.spinner("Loading DSE market feeds..."):
    prices, market_status, market_info, trading_codes, feed_diag = load_live_data()

if prices.empty:
    st.error("No live or fallback price data returned.")
    st.stop()

prices["ltp"] = to_number(prices["ltp"])
prices["price_source"] = prices.get("price_source", pd.Series("Unknown", index=prices.index)).fillna("Unknown").astype(str).str.strip()

# --- Value fallback: compute value = ltp * volume when BDShare value is 0/NaN ---
prices["volume"] = to_number(prices["volume"]) if "volume" in prices.columns else 0.0
prices["value"] = to_number(prices["value"]) if "value" in prices.columns else np.nan
calc_val = prices["ltp"].fillna(0) * prices["volume"].fillna(0)
prices["value"] = prices["value"].where(prices["value"].notna() & (prices["value"] > 0), calc_val)

st.session_state["price_lookup"] = {str(r["symbol"]).upper(): float(r["ltp"]) for _, r in prices.iterrows() if pd.notna(r["ltp"]) and float(r["ltp"]) > 0}

positive_prices = prices[prices["ltp"].notna() & prices["ltp"].gt(0)].copy()
current_feed_prices = positive_prices[positive_prices["price_source"].str.lower().eq("current trade feed")].copy()
fallback_prices = positive_prices[positive_prices["price_source"].str.lower().str.contains("fallback", na=False)].copy()
missing_or_invalid_prices = len(prices) - len(positive_prices)

valid_prices = current_feed_prices.copy()
candidates = valid_prices.copy()
if exclude_mutual_funds:
    candidates = candidates[~candidates["symbol"].str.endswith("MF", na=False)].copy()

candidates["ranking_activity"] = to_number(candidates["value"]) if "value" in candidates.columns else np.nan
if candidates["ranking_activity"].notna().any():
    candidates = candidates.sort_values("ranking_activity", ascending=False, na_position="last")
    ranking_method = "Traded value"
elif "volume" in candidates.columns and to_number(candidates["volume"]).notna().any():
    candidates["ranking_activity"] = to_number(candidates["volume"])
    candidates = candidates.sort_values("ranking_activity", ascending=False, na_position="last")
    ranking_method = "Volume"
else:
    candidates = candidates.sort_values("symbol")
    ranking_method = "Symbol"

if min_value_lakh > 0 and candidates["ranking_activity"].notna().any() and ranking_method == "Traded value":
    candidates = candidates[candidates["ranking_activity"] >= min_value_lakh * 100000].copy()

selected_symbols = candidates["symbol"].dropna().drop_duplicates().tolist()

# ============================================================
# MARKET INTELLIGENCE
# ============================================================

st.subheader("Market Intelligence")

d1, d2, d3, d4 = st.columns(4)
d1.metric("Current-feed eligible", f"{len(valid_prices):,}")
d2.metric("Fallback excluded", f"{len(fallback_prices):,}")
d3.metric("Missing / invalid", f"{missing_or_invalid_prices:,}")
d4.metric("Ranking universe", f"{len(selected_symbols):,}")

stock_helpers.render_market_summary_strip(valid_prices, market_info)

market_df = normalize_columns(market_info)
if not market_df.empty:
    date_col = next((c for c in market_df.columns if c in ["date", "trading_date", "datetime"]), None)
    dsex_col = next((c for c in market_df.columns if "dsex" in c), None)
    if date_col and dsex_col:
        market_df[date_col] = pd.to_datetime(market_df[date_col], errors="coerce", dayfirst=True)
        market_df[dsex_col] = to_number(market_df[dsex_col])
        chart_df = market_df.dropna(subset=[date_col, dsex_col]).sort_values(date_col)
        if not chart_df.empty:
            fig = px.line(chart_df, x=date_col, y=dsex_col, title="DSEX Index Trend")
            fig.update_traces(line=dict(width=2.4, color="#16c784"), fill="tozeroy", fillcolor="rgba(22,199,132,0.10)")
            fig.update_layout(paper_bgcolor="#000000", plot_bgcolor="#000000", font=dict(color="#e5e7eb"), margin=dict(l=12, r=12, t=48, b=12), height=340)
            st.plotly_chart(fig, use_container_width=True)


# --- Fast parallel sector map (top 35 active symbols, max 6s timeout) ---
@st.cache_data(ttl=3600, show_spinner=False)
def get_sector_category_maps(symbols_tuple, max_symbols=35):
    sec_map, cat_map = {}, {}
    subset = list(symbols_tuple)[:max_symbols]

    def _fetch(sym):
        try:
            det, err = load_company_details(sym)
            if det and not err:
                p = stock_helpers.extract_profile(det)
                return sym, p.get("sector") or "", p.get("category") or ""
        except Exception:
            pass
        return sym, "", ""

    try:
        with ThreadPoolExecutor(max_workers=6) as ex:
            futs = [ex.submit(_fetch, s) for s in subset]
            done, _ = wait(futs, timeout=6)
            for f in done:
                try:
                    sym, sec, cat = f.result(timeout=1)
                    if sec:
                        sec_map[sym] = sec
                    if cat:
                        cat_map[sym] = cat
                except Exception:
                    continue
    except Exception:
        pass
    return sec_map, cat_map


top_active = valid_prices.sort_values("value", ascending=False)["symbol"].dropna().unique().tolist() if "value" in valid_prices.columns else selected_symbols[:35]
sector_map, category_map = get_sector_category_maps(tuple(top_active[:35]), 35)

st.markdown("#### Market Heatmap")
stock_helpers.render_sector_heatmap(valid_prices, sector_map)

st.markdown("#### Sector Analytics")
stock_helpers.render_sector_stacked_bars(valid_prices, sector_map, category_map)

st.markdown("#### Circuit / Halt Shares · Upcoming Events · Block / Large Transactions")
news_df_main, _ = load_news()
stock_helpers.render_circuit_halt_and_events(valid_prices, news_df_main)

# ============================================================
# TECHNICAL RESEARCH & STOCK RANKING
# ============================================================

st.subheader("Technical Research & Stock Ranking")

for _k, _v in [
    ("ranking_cache", None), ("diagnostics_cache", None),
    ("diagnostic_rows_cache", []), ("history_cache_state", {}),
    ("selected_symbols_cache", []), ("ranking_method_cache", ranking_method),
    ("ranking_run_at_cache", ""), ("ranking_run_id_cache", None),
]:
    if _k not in st.session_state:
        st.session_state[_k] = _v

if st.session_state["ranking_cache"] is None:
    try:
        latest_saved = db.get_latest_technical_ranking_run()
        if latest_saved:
            ranking_json = latest_saved.get("ranking_json") or "[]"
            st.session_state["ranking_cache"] = pd.read_json(ranking_json) if ranking_json and ranking_json != "[]" else pd.DataFrame()
            st.session_state["diagnostics_cache"] = json.loads(latest_saved.get("diagnostics_json") or "{}")
            st.session_state["diagnostic_rows_cache"] = json.loads(latest_saved.get("diagnostic_rows_json") or "[]")
            st.session_state["ranking_method_cache"] = latest_saved.get("ranking_method") or ranking_method
            st.session_state["ranking_run_at_cache"] = latest_saved.get("run_at") or ""
            st.session_state["ranking_run_id_cache"] = latest_saved.get("id")
    except Exception:
        pass

run_ranking_btn = st.button("Run Technical Ranking Now (Full DSE Universe)", type="primary", use_container_width=True)

if run_ranking_btn:
    end_date = today_dhaka()
    start_date = end_date - timedelta(days=HISTORY_DAYS)
    ranking_results = []
    diagnostics = {"selected": len(selected_symbols), "successful_analysis": 0, "no_historical_data": 0, "stale_historical_data": 0, "future_dates": 0, "insufficient_technical_data": 0, "history_errors": 0}
    diagnostic_rows = []
    history_cache = {}
    progress = st.progress(0)
    status_text = st.empty()

    for i, symbol in enumerate(selected_symbols):
        status_text.write(f"Analysing {symbol} ({i + 1}/{len(selected_symbols)})")
        raw_history, history_error = load_history(symbol, start_date.isoformat(), end_date.isoformat())
        if history_error:
            diagnostics["history_errors"] += 1
            progress.progress((i + 1) / max(len(selected_symbols), 1))
            continue
        if raw_history.empty:
            diagnostics["no_historical_data"] += 1
            progress.progress((i + 1) / max(len(selected_symbols), 1))
            continue
        latest_date = raw_history["date"].max()
        today_naive = pd.Timestamp(today_dhaka())
        if latest_date > today_naive or (today_naive - latest_date).days > freshness_days or len(raw_history) < 50:
            diagnostics["insufficient_technical_data"] += 1
            progress.progress((i + 1) / max(len(selected_symbols), 1))
            continue

        technical = calculate_technical_indicators(raw_history)
        result = score_stock(technical)
        if result is None:
            diagnostics["insufficient_technical_data"] += 1
            progress.progress((i + 1) / max(len(selected_symbols), 1))
            continue

        diagnostics["successful_analysis"] += 1
        history_cache[symbol] = technical
        live_row = candidates[candidates["symbol"].eq(symbol)]
        live = live_row.iloc[0] if not live_row.empty else {}
        result["Symbol"] = symbol
        result["LTP"] = live.get("ltp", np.nan) if isinstance(live, pd.Series) else np.nan
        result["Traded Value"] = live.get("value", np.nan) if isinstance(live, pd.Series) else np.nan
        result["Volume"] = live.get("volume", np.nan) if isinstance(live, pd.Series) else np.nan
        result["Price Source"] = live.get("price_source", "Historical") if isinstance(live, pd.Series) else "Historical"
        result["History Rows"] = len(raw_history)
        result["History Age (days)"] = (today_naive - latest_date).days
        ranking_results.append(result)
        progress.progress((i + 1) / max(len(selected_symbols), 1))

    progress.empty()
    status_text.empty()

    ranking = pd.DataFrame(ranking_results)
    if not ranking.empty:
        ranking = ranking.sort_values(["score", "Traded Value"], ascending=[False, False], na_position="last").reset_index(drop=True)
        ranking.insert(0, "Rank", np.arange(1, len(ranking) + 1))

    run_at_str = db.now_dhaka_str()
    st.session_state["ranking_cache"] = ranking
    st.session_state["diagnostics_cache"] = diagnostics
    st.session_state["history_cache_state"] = history_cache
    st.session_state["ranking_run_at_cache"] = run_at_str

    try:
        new_id = db.save_technical_ranking_run(
            run_at=run_at_str, ranking_method=ranking_method,
            selected_count=len(selected_symbols),
            successful_count=diagnostics.get("successful_analysis", 0),
            diagnostics=diagnostics, diagnostic_rows=diagnostic_rows, ranking_df=ranking,
        )
        st.session_state["ranking_run_id_cache"] = new_id
        st.success(f"Technical ranking saved at {run_at_str} (Dhaka time).")
    except Exception as exc:
        st.warning(f"Ranking completed but could not save: {exc}")

ranking = st.session_state["ranking_cache"]
diagnostics = st.session_state["diagnostics_cache"]
history_cache = st.session_state["history_cache_state"]
ranking_run_at = st.session_state.get("ranking_run_at_cache", "")

if ranking is None:
    st.info("No saved technical ranking found. Click 'Run Technical Ranking Now' when you want fresh research.")
else:
    if ranking_run_at:
        st.info(f"Last completed technical ranking: {ranking_run_at} (Dhaka time).")

    if isinstance(ranking, pd.DataFrame) and not ranking.empty:
        visible_cols = [c for c in ["Rank", "Symbol", "score", "rating", "rsi", "return_5d", "return_20d", "LTP", "Traded Value", "Volume", "History Rows", "History Age (days)"] if c in ranking.columns]
        visible_ranking = ranking if display_limit == "All" else ranking.head(int(display_limit))
        st.dataframe(visible_ranking[visible_cols].rename(columns={"score": "Score", "rating": "Rating", "rsi": "RSI", "return_5d": "5D Return %", "return_20d": "20D Return %"}), use_container_width=True, hide_index=True)
        st.download_button("Download full stock ranking CSV", ranking.to_csv(index=False).encode("utf-8-sig"), file_name=f"invest_ai_bd_ranking_{today_dhaka().isoformat()}.csv", mime="text/csv")

    with st.expander("Previous saved technical ranking runs", expanded=False):
        runs = db.list_technical_ranking_runs(15)
        if runs:
            st.dataframe(pd.DataFrame(runs), use_container_width=True, hide_index=True)

# ============================================================
# INSTRUMENT RESEARCH + PERSISTENT AI ADVICE
# ============================================================

st.subheader("Instrument Research")

available_symbols = sorted(set(prices["symbol"].dropna().astype(str).tolist()))
default_symbol = ranking.iloc[0]["Symbol"] if isinstance(ranking, pd.DataFrame) and not ranking.empty else (available_symbols[0] if available_symbols else "")
selected_symbol = st.selectbox("Select DSE trading symbol", available_symbols, index=available_symbols.index(default_symbol) if default_symbol in available_symbols else 0)

if selected_symbol:
    selected_history = history_cache.get(selected_symbol)
    if selected_history is None:
        with st.spinner(f"Loading history for {selected_symbol}..."):
            end_date = today_dhaka()
            start_date = end_date - timedelta(days=HISTORY_DAYS)
            raw, _ = load_history(selected_symbol, start_date.isoformat(), end_date.isoformat())
            selected_history = calculate_technical_indicators(raw) if not raw.empty else pd.DataFrame()

    if selected_history is not None and not selected_history.empty:
        last = selected_history.iloc[-1]
        selected_score = score_stock(selected_history)
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Latest close", f"{last['close']:.2f}")
        c2.metric("RSI (14)", f"{last['RSI14']:.2f}" if pd.notna(last.get("RSI14")) else "N/A")
        c3.metric("MACD", f"{last['MACD']:.3f}" if pd.notna(last.get("MACD")) else "N/A")
        c4.metric("Technical score", f"{selected_score['score']:.1f}/100" if selected_score else "N/A")
        st.write(rule_based_comment(last))

        tab_line, tab_candle = st.tabs(["Multi-Panel StockNow Chart", "Line Chart (MAs)"])
        with tab_line:
            stock_helpers.render_candlestick(selected_symbol, selected_history)
        with tab_candle:
            price_fig = go.Figure()
            price_fig.add_trace(go.Scatter(x=selected_history["date"], y=selected_history["close"], name="Close"))
            for col in ["SMA20", "SMA50", "EMA20", "EMA50"]:
                if col in selected_history:
                    price_fig.add_trace(go.Scatter(x=selected_history["date"], y=selected_history[col], name=col))
            price_fig.update_layout(title=f"{selected_symbol} · Price & Moving Averages", paper_bgcolor="#000000", plot_bgcolor="#000000", font=dict(color="#e5e7eb"), height=420)
            st.plotly_chart(price_fig, use_container_width=True)

    st.markdown("#### AI-Wise Advice")
    st.caption("Saved with date & time in database. Updates only when you click 'Generate Fresh AI Advice'.")
    latest_advice = None
    try:
        latest_advice = db.get_latest_ai_advice(selected_symbol)
    except Exception:
        pass

    if latest_advice:
        st.success(
            f"Last saved AI advice for {selected_symbol}: "
            f"{latest_advice.get('run_at')} · Model: {latest_advice.get('model')} · "
            f"Action: {latest_advice.get('action')} · Confidence: {latest_advice.get('confidence')}"
        )
        st.markdown(latest_advice.get("advice_text") or "")
    else:
        st.info(f"No saved AI advice for {selected_symbol} yet. Click 'Generate Fresh AI Advice'.")

    if st.button("Generate Fresh AI Advice", type="primary", key="generate_fresh_ai_advice"):
        groq_key = _secret_value("GROQ_COMPARE_API_KEY") or _secret_value("GROQ_API_KEY")
        gemini_key = _secret_value("GEMINI_API_KEY")
        model_used = ""
        advice_text = ""
        context = {
            "symbol": selected_symbol,
            "latest_close": float(selected_history.iloc[-1]["close"]) if selected_history is not None and not selected_history.empty else None,
            "technical_score": score_stock(selected_history) if selected_history is not None and not selected_history.empty else None,
            "rule_comment": rule_based_comment(selected_history.iloc[-1]) if selected_history is not None and not selected_history.empty else "",
        }
        prompt = (
            f"Give a concise institutional equity research advice for DSE stock {selected_symbol} "
            f"using only the supplied context: {json.dumps(context, default=str)}. "
            "Include: Action (Buy/Hold/Avoid/Watch), Confidence (Low/Medium/High), 3 key data-driven reasons, key risks, and disclaimer."
        )
        try:
            if groq_key:
                model_used = _secret_value("GROQ_COMPARE_MODEL", "openai/gpt-oss-120b")
                advice_text = stock_helpers.call_provider("Groq", groq_key, model_used, prompt, timeout=60)
            elif gemini_key:
                model_used = _secret_value("GEMINI_MODEL", "gemini-3.5-flash-lite")
                advice_text = stock_helpers.call_provider("Gemini", gemini_key, model_used, prompt, timeout=60)
            else:
                st.error("No Groq or Gemini API key configured.")
        except Exception as exc:
            st.error(f"AI advice failed: {exc}")

        if advice_text:
            run_at_str = db.now_dhaka_str()
            low_txt = advice_text.lower()
            action = "Buy / Accumulate" if ("buy" in low_txt or "accumulate" in low_txt) else ("Avoid / Sell" if ("avoid" in low_txt or "sell" in low_txt) else ("Hold" if "hold" in low_txt else "Watch"))
            confidence = "High" if "high" in low_txt else ("Low" if "low" in low_txt else "Medium")
            try:
                db.save_ai_advice(
                    run_at=run_at_str, symbol=selected_symbol, model=model_used,
                    action=action, confidence=confidence,
                    score=context.get("technical_score", {}).get("score") if isinstance(context.get("technical_score"), dict) else None,
                    advice_text=advice_text, raw_json=json.dumps(context, default=str),
                )
                st.success(f"Fresh AI advice saved for {selected_symbol} at {run_at_str}.")
                st.rerun()
            except Exception as exc:
                st.warning(f"Could not save advice: {exc}")

    with st.expander("Company Profile, Fundamentals, Shareholding & Tables", expanded=False):
        pe_df, _ = load_pe_data()
        pe_norm = normalize_columns(pe_df)
        details, details_error = load_company_details(selected_symbol)
        if details_error:
            st.caption(f"Company details unavailable: {details_error}")
        elif details is not None:
            stock_helpers.render_fundamentals(details, pe_norm if not pe_norm.empty else None, selected_symbol, selected_history)
            stock_helpers.render_shareholding(details)
        if selected_history is not None and not selected_history.empty:
            stock_helpers.render_price_table(selected_history, 90)
            long_raw, _ = load_history(selected_symbol, (today_dhaka() - timedelta(days=SEASONALITY_DAYS)).isoformat(), today_dhaka().isoformat())
            if not long_raw.empty:
                stock_helpers.render_seasonality(long_raw)

# ============================================================
# SHAREHOLDING MOVEMENT SCANNER (TIMESTAMPED)
# ============================================================

st.divider()
st.subheader("Shareholding Movement Scanner")

if "ownership_scan_df" not in st.session_state:
    st.session_state["ownership_scan_df"] = None
if "ownership_scan_run_at" not in st.session_state:
    st.session_state["ownership_scan_run_at"] = ""
if "ownership_scan_run_id" not in st.session_state:
    st.session_state["ownership_scan_run_id"] = None

if st.session_state["ownership_scan_df"] is None:
    try:
        latest_own = db.get_latest_ownership_scan_run()
        if latest_own:
            results_json = latest_own.get("results_json") or "[]"
            st.session_state["ownership_scan_df"] = pd.read_json(results_json) if results_json and results_json != "[]" else pd.DataFrame()
            st.session_state["ownership_scan_run_at"] = latest_own.get("run_at") or ""
            st.session_state["ownership_scan_run_id"] = latest_own.get("id")
    except Exception:
        pass

if st.button("Scan DSE universe for ownership changes", key="ownership_scan_button", use_container_width=True):
    from ownership import find_shareholding_changes
    ownership_rows = []
    ownership_progress = st.progress(0.0)
    ownership_status = st.empty()
    for idx, symbol in enumerate(selected_symbols):
        ownership_status.write(f"Checking {symbol} ({idx + 1}/{len(selected_symbols)})")
        raw_details, detail_error = load_company_details(symbol)
        if raw_details is not None and not detail_error:
            res = find_shareholding_changes(raw_details)
            if res:
                row = {
                    "Symbol": symbol,
                    "Latest date": res["latest_date"].date() if hasattr(res["latest_date"], "date") else res["latest_date"],
                    "Previous date": res["prev_date"].date() if hasattr(res["prev_date"], "date") else res["prev_date"],
                }
                core_positive = 0
                for cat in ["director", "govt", "institute", "foreign", "public"]:
                    ch = res["changes"].get(cat)
                    if ch is not None:
                        row[f"{cat.title()} change"] = round(ch, 4)
                        row[f"{cat.title()} latest %"] = round(res["latest_values"].get(cat, float("nan")), 2)
                        if cat in ["director", "govt", "institute", "foreign"] and ch > 0:
                            core_positive += 1
                row["Positive core categories"] = core_positive
                row["Core positive count"] = core_positive
                ownership_rows.append(row)
        ownership_progress.progress((idx + 1) / max(len(selected_symbols), 1))

    ownership_status.empty()
    ownership_progress.empty()
    if ownership_rows:
        ownership_df = pd.DataFrame(ownership_rows).sort_values(["Core positive count", "Symbol"], ascending=[False, True]).reset_index(drop=True)
        ownership_df.insert(0, "Rank", np.arange(1, len(ownership_df) + 1))
        run_at_str = db.now_dhaka_str()
        display_df = ownership_df.drop(columns=["Core positive count"], errors="ignore")
        st.session_state["ownership_scan_df"] = display_df
        st.session_state["ownership_scan_run_at"] = run_at_str
        try:
            new_id = db.save_ownership_scan_run(run_at_str, ownership_df["Symbol"].nunique(), len(ownership_df), display_df)
            st.session_state["ownership_scan_run_id"] = new_id
        except Exception as exc:
            st.warning(f"Could not save ownership scan: {exc}")
        st.rerun()
    else:
        st.warning("No shareholding tables with at least two date rows were found.")

own_df = st.session_state.get("ownership_scan_df")
own_run_at = st.session_state.get("ownership_scan_run_at", "")
if isinstance(own_df, pd.DataFrame) and not own_df.empty:
    if own_run_at:
        st.info(f"Last completed shareholding movement scan: {own_run_at} (Dhaka time).")
    st.dataframe(own_df, use_container_width=True, hide_index=True)
    st.download_button("Download ownership movement scan CSV", own_df.to_csv(index=False).encode("utf-8-sig"), file_name=f"invest_ai_bd_ownership_changes_{today_dhaka().isoformat()}.csv", mime="text/csv")
    with st.expander("Previous saved ownership scans", expanded=False):
        own_runs = db.list_ownership_scan_runs(15)
        if own_runs:
            st.dataframe(pd.DataFrame(own_runs), use_container_width=True, hide_index=True)
else:
    st.caption("No saved ownership movement scan yet.")

# ============================================================
# LIVE MARKET WATCH & NEWS
# ============================================================

st.subheader("Live Market Watch")
watch_cols = [c for c in ["symbol", "ltp", "change", "trade", "value", "volume", "price_source"] if c in valid_prices.columns]
if watch_cols:
    movers = valid_prices.copy()
    if "change" in movers.columns:
        movers = movers.sort_values("change", ascending=False, na_position="last")
    st.dataframe(movers[watch_cols].head(30), use_container_width=True, hide_index=True)

with st.expander("DSE News & Announcements", expanded=False):
    news_df, news_error = load_news()
    if news_error:
        st.info(f"News feed unavailable: {news_error}")
    elif news_df.empty:
        st.info("No news items returned.")
    else:
        stock_helpers.render_news_cards(news_df, selected_symbol)

# ============================================================
# RISK & POSITION SIZING
# ============================================================

st.subheader("Risk & Position Sizing")
risk_a, risk_b, risk_c = st.columns(3)
with risk_a:
    capital = st.number_input("Portfolio value (BDT)", min_value=0.0, value=100000.0, step=10000.0)
with risk_b:
    risk_pct = st.number_input("Risk budget per idea (%)", min_value=0.1, max_value=5.0, value=1.0, step=0.1)
with risk_c:
    entry_price = st.number_input("Illustrative entry price (BDT)", min_value=0.0, value=100.0, step=1.0)
stop_pct = st.slider("Illustrative stop distance (%)", 1, 30, 8)
if entry_price > 0:
    risk_amount = capital * risk_pct / 100
    stop_price = entry_price * (1 - stop_pct / 100)
    per_share_risk = entry_price - stop_price
    quantity = math.floor(risk_amount / per_share_risk) if per_share_risk > 0 else 0
    st.write(f"Risk budget: **৳{risk_amount:,.2f}** · Illustrative stop: **৳{stop_price:,.2f}** · Quantity: **{quantity:,} shares** · Est. value: **৳{quantity * entry_price:,.2f}**")

import time

import time

# ============================================================
# MULTI-MODEL AI COMPARISON (Upgraded, free-tier safe)
# ============================================================

AI_PROVIDERS = {
    "Groq-120B": {
        "secret": "GROQ_COMPARE_API_KEY",
        "model_secret": "GROQ_COMPARE_MODEL",
        "default_model": "openai/gpt-oss-120b",
        "role": "technical momentum analyst",
        "samples": 1,
        "rows": 18,
    },
    "Groq-20B": {
        "secret": "GROQ_COMPARE_API_KEY",
        "model_secret": "GROQ_COMPARE_MODEL_2",
        "default_model": "openai/gpt-oss-20b",
        "role": "liquidity and risk analyst",
        "samples": 1,
        "rows": 18,
    },
    "OpenRouter-Llama": {
        "secret": "OPENROUTER_API_KEY",
        "model_secret": "OPENROUTER_MODEL",
        "default_model": "meta-llama/llama-3.3-70b-instruct:free",
        "role": "value and fundamentals analyst",
        "samples": 1,
        "rows": 25,
    },
    "Gemini": {
        "secret": "GEMINI_API_KEY",
        "model_secret": "GEMINI_MODEL",
        "default_model": "gemini-3.5-flash-lite",
        "role": "contrarian risk analyst",
        "samples": 2,
        "rows": 25,
    },
}

CONFIDENCE_WEIGHT = {"high": 0.9, "medium": 0.6, "low": 0.3}


def _extract_json_block(text):
    """Strip markdown fences and extract first {...} JSON block."""
    if not text:
        return None
    t = str(text).strip()
    # Remove ```json ... ``` fences
    t = re.sub(r"^```(?:json)?\s*", "", t, flags=re.IGNORECASE)
    t = re.sub(r"\s*```$", "", t)
    start = t.find("{")
    end = t.rfind("}")
    if start != -1 and end != -1 and end > start:
        return t[start:end + 1]
    return t


def _parse_json_picks(text, known_symbols):
    picks = []
    if not text:
        return picks
    block = _extract_json_block(text)
    try:
        data = json.loads(block)
        raw_picks = data.get("picks", data if isinstance(data, list) else [])
        for i, item in enumerate(raw_picks[:5], start=1):
            sym = str(item.get("symbol", "")).upper().strip()
            if sym in known_symbols:
                picks.append({
                    "symbol": sym,
                    "rank": i,
                    "confidence": str(item.get("confidence", "medium")).lower(),
                    "rationale": str(item.get("rationale", ""))[:300],
                    "key_risk": str(item.get("key_risk", ""))[:200],
                })
        if picks:
            return picks
    except Exception:
        pass

    # Regex fallback
    upper = str(text).upper()
    found = []
    for sym in known_symbols:
        pattern = r"(?<![A-Z0-9])" + re.escape(str(sym).upper()) + r"(?![A-Z0-9])"
        m = re.search(pattern, upper)
        if m:
            found.append((m.start(), str(sym).upper()))
    found.sort(key=lambda x: x[0])
    seen = set()
    for _pos, sym in found:
        if sym not in seen:
            seen.add(sym)
            picks.append({
                "symbol": sym,
                "rank": len(picks) + 1,
                "confidence": "medium",
                "rationale": "",
                "key_risk": "",
            })
        if len(picks) == 5:
            break
    return picks


def _build_structured_prompt(role, candidate_payload):
    return (
        "Select UP TO FIVE stocks ONLY from the supplied candidate list. "
        "Return ONLY valid JSON (no markdown, no prose) with this exact shape:\n"
        '{"picks":[{"symbol":"TICKER","rank":1,"confidence":"high|medium|low",'
        '"rationale":"one sentence","key_risk":"one sentence"}],'
        '"reviewed_rows":18,"disclaimer":"Research only, not a buy/sell instruction."}\n'
        "Candidate data:\n" + json.dumps(candidate_payload, ensure_ascii=False, default=str)
    )


def _strict_json_system(role):
    return (
        f"You are a cautious Bangladesh DSE {role}. Use only supplied data. Never invent facts. "
        "Respond with raw JSON only. Do not wrap in markdown fences. Do not add text before or after JSON."
    )


def _call_with_samples(provider, api_key, model, prompt, samples, system_msg=None):
    results = []
    for _ in range(max(1, samples)):
        try:
            ans = stock_helpers.call_provider(
                provider, api_key, model, prompt, timeout=90, system_msg=system_msg
            )
            results.append(("ok", ans))
        except Exception as exc:
            results.append(("err", f"{type(exc).__name__}: {exc}"))
        if samples > 1:
            time.sleep(1.5)
    return results


def render_five_model_comparison():
    st.divider()
    st.subheader("Multi-Model AI Stock Research Comparison")

    ranking_df = ranking if isinstance(ranking, pd.DataFrame) else pd.DataFrame()
    if ranking_df.empty:
        st.info("Run technical ranking first.")
        return

    ready = {name: _secret_value(cfg["secret"]) for name, cfg in AI_PROVIDERS.items()}
    status_cols = st.columns(len(AI_PROVIDERS))
    for col, (name, key) in zip(status_cols, ready.items()):
        col.metric(name, "Connected" if key else "Not configured")

    if st.button("Test all provider connections", use_container_width=True):
        for _name, _cfg in AI_PROVIDERS.items():
            _key = ready.get(_name, "")
            if not _key:
                st.warning(f"{_name}: Not configured")
                continue
            _model = _secret_value(_cfg["model_secret"], _cfg["default_model"])
            _ok, _msg = stock_helpers.test_provider(_name, _key, _model)
            if _ok:
                st.success(f"{_name} · {_model}: {_msg}")
            else:
                st.error(f"{_name} · {_model}: {_msg}")

    if st.button("Run multi-model comparison", type="primary", disabled=not any(ready.values()), use_container_width=True):
        compact_cols = [
            c for c in ["Rank", "Symbol", "score", "rating", "rsi", "return_5d", "return_20d"]
            if c in ranking_df.columns
        ]
        full_payload = (
            ranking_df[compact_cols]
            .round(2)
            .replace({np.nan: None})
            .to_dict(orient="records")
        )

        outputs = {}
        progress_ai = st.progress(0)

        for idx, (name, cfg) in enumerate(AI_PROVIDERS.items(), start=1):
            key = ready[name]
            if not key:
                outputs[name] = {
                    "status": "Not configured",
                    "text": "Add API key to Streamlit Secrets.",
                    "picks": [],
                }
                progress_ai.progress(idx / len(AI_PROVIDERS))
                continue

            model = _secret_value(cfg["model_secret"], cfg["default_model"])
            n_rows = cfg.get("rows", 20)
            payload = full_payload[:n_rows]
            prompt = _build_structured_prompt(cfg["role"], payload)
            sys_msg = _strict_json_system(cfg["role"])

            results = _call_with_samples(name, key, model, prompt, cfg.get("samples", 1), system_msg=sys_msg)
            ok_texts = [t for st_code, t in results if st_code == "ok"]
            err_texts = [t for st_code, t in results if st_code == "err"]

            symbol_votes = {}
            known = ranking_df["Symbol"].astype(str).str.upper().tolist()
            for txt in ok_texts:
                for p in _parse_json_picks(txt, known):
                    sym = p["symbol"]
                    symbol_votes.setdefault(sym, {"ranks": [], "confidence": [], "rationale": "", "key_risk": ""})
                    symbol_votes[sym]["ranks"].append(p["rank"])
                    symbol_votes[sym]["confidence"].append(p["confidence"])
                    if p["rationale"] and not symbol_votes[sym]["rationale"]:
                        symbol_votes[sym]["rationale"] = p["rationale"]
                    if p["key_risk"] and not symbol_votes[sym]["key_risk"]:
                        symbol_votes[sym]["key_risk"] = p["key_risk"]

            merged_picks = []
            for sym, v in symbol_votes.items():
                avg_rank = sum(v["ranks"]) / len(v["ranks"])
                conf_w = sum(CONFIDENCE_WEIGHT.get(c, 0.6) for c in v["confidence"]) / len(v["confidence"])
                merged_picks.append({
                    "symbol": sym,
                    "rank": round(avg_rank, 1),
                    "confidence": max(set(v["confidence"]), key=v["confidence"].count),
                    "confidence_weight": round(conf_w, 2),
                    "rationale": v["rationale"],
                    "key_risk": v["key_risk"],
                })
            merged_picks.sort(key=lambda x: x["rank"])
            merged_picks = merged_picks[:5]

            if ok_texts:
                status = f"Completed · {model}"
            else:
                err_short = err_texts[0][:160] if err_texts else "Unknown error"
                status = f"Request failed: {err_short}"

            outputs[name] = {
                "status": status,
                "text": "\n\n---\n\n".join(ok_texts if ok_texts else err_texts),
                "picks": merged_picks,
            }
            progress_ai.progress(idx / len(AI_PROVIDERS))

        progress_ai.empty()
        st.session_state["five_model_outputs"] = outputs

    outputs = st.session_state.get("five_model_outputs", {})
    if not outputs:
        return

    for name, result in outputs.items():
        if not result:
            continue
        with st.expander(f"{name} · {result.get('status', '')}", expanded=result.get("status", "").startswith("Request failed")):
            st.markdown(result.get("text", ""))

    st.markdown("---")
    st.markdown("#### Structured picks per model")
    rows = []
    consensus_map = {}
    for name, res in outputs.items():
        for p in res.get("picks", []):
            rows.append({
                "Model": name,
                "Rank": p["rank"],
                "Symbol": p["symbol"],
                "Confidence": p["confidence"],
                "Confidence weight": p["confidence_weight"],
                "Rationale": p["rationale"],
                "Key risk": p["key_risk"],
            })
            consensus_map.setdefault(p["symbol"], []).append(name)

    if rows:
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
    else:
        st.info("No structured picks parsed. Expand the model boxes above to see raw replies or exact error.")

    st.markdown("#### Consensus ranking (weighted by rank + confidence)")
    if consensus_map:
        score_rows = []
        for sym, models in consensus_map.items():
            weights = []
            for name in models:
                for p in outputs[name].get("picks", []):
                    if p["symbol"] == sym:
                        weights.append(p["confidence_weight"] / max(p["rank"], 1))
            weighted_score = sum(weights) / len(weights) * len(models) if weights else 0
            score_rows.append({
                "Symbol": sym,
                "Models choosing": len(models),
                "Models": ", ".join(models),
                "Weighted consensus score": round(weighted_score, 2),
            })
        df_cons = pd.DataFrame(score_rows).sort_values("Weighted consensus score", ascending=False)
        st.dataframe(df_cons, use_container_width=True, hide_index=True)
    else:
        st.info("No consensus data available.")

    if st.button("Save all model picks to Supabase", key="save_ai_picks_button", use_container_width=True):
        completed = {
            name: res for name, res in outputs.items()
            if res and str(res.get("status", "")).startswith("Completed")
        }
        if not completed:
            st.warning("No completed model outputs to save.")
        else:
            run_id = db.save_ai_run(
                models=",".join(completed.keys()),
                rows_sent=20,
                note="Upgraded structured multi-model comparison",
            )
            pred_rows = []
            for name, res in completed.items():
                for p in res.get("picks", []):
                    pred_rows.append({
                        "model": name,
                        "rank": int(round(float(p["rank"]))),
                        "symbol": p["symbol"],
                        "remark": f"{p['rationale']} | Risk: {p['key_risk']} | Conf: {p['confidence']}",
                    })
            if pred_rows:
                today_str = today_dhaka().isoformat()
                n = db.save_ai_predictions(today_str, pred_rows, run_id=run_id)
                st.success(f"Saved {n} structured picks for {today_str}.")
            else:
                st.info("No structured picks to save.")


render_five_model_comparison()
# ============================================================
# PRIVATE AI RESEARCH DESK  (Upgraded - DSE Investment Genius)
# ============================================================

st.divider()
st.subheader("Private AI Research Desk")
st.caption("Powered by DSE Investment Genius · Educational research only")

api_key = _read_app_secret("GROQ_API_KEY")
assistant_password = _read_app_secret("AI_ASSISTANT_PASSWORD")

if not api_key or not assistant_password:
    st.warning("Add GROQ_API_KEY and AI_ASSISTANT_PASSWORD in Streamlit Secrets.")
else:
    if "ai_assistant_authenticated" not in st.session_state:
        st.session_state.ai_assistant_authenticated = False
    if "ai_assistant_messages" not in st.session_state:
        st.session_state.ai_assistant_messages = []

    if not st.session_state.ai_assistant_authenticated:
        with st.form("ai_assistant_login_form"):
            entered_password = st.text_input("Private assistant password", type="password")
            login_clicked = st.form_submit_button("Unlock AI assistant")
        if login_clicked:
            if hmac.compare_digest(entered_password, assistant_password):
                st.session_state.ai_assistant_authenticated = True
                st.rerun()
            else:
                st.error("Incorrect password.")
    else:
        if st.button("Lock assistant", key="ai_lock_button"):
            st.session_state.ai_assistant_authenticated = False
            st.session_state.ai_assistant_messages = []
            st.rerun()

        # ---------- Display chat history ----------
        for message in st.session_state.ai_assistant_messages:
            with st.chat_message(message["role"]):
                st.markdown(message["content"])

        # ---------- Chat input ----------
        user_prompt = st.chat_input("Ask anything about rankings, stocks, risk, portfolio, sectors...")

        if user_prompt:
            # Truncate very long user input
            clean_prompt = user_prompt.strip()[:3500]
            st.session_state.ai_assistant_messages.append({"role": "user", "content": clean_prompt})

            with st.chat_message("user"):
                st.markdown(clean_prompt)

            # ==================================================
            # BUILD RICH CONTEXT
            # ==================================================
            ranking_df = ranking if isinstance(ranking, pd.DataFrame) else pd.DataFrame()

            # Market summary (safe)
            market_summary = {}
            try:
                if isinstance(prices, pd.DataFrame) and not prices.empty:
                    trade_sum = stock_helpers.to_num(prices["trade"]).sum() if "trade" in prices.columns else None
                    vol_sum = stock_helpers.to_num(prices["volume"]).sum() if "volume" in prices.columns else None
                    val_sum = stock_helpers.to_num(prices["value"]).sum() if "value" in prices.columns else None
                    chg = stock_helpers.to_num(prices["change"]) if "change" in prices.columns else pd.Series(dtype=float)
                    market_summary = {
                        "total_trades": int(trade_sum) if pd.notna(trade_sum) else None,
                        "total_volume_cr": round(float(vol_sum) / 1e7, 2) if pd.notna(vol_sum) else None,
                        "total_value_cr": round(float(val_sum) / 1e7, 2) if pd.notna(val_sum) else None,
                        "advanced": int((chg > 0).sum()),
                        "declined": int((chg < 0).sum()),
                        "unchanged": int((chg == 0).sum()),
                    }
            except Exception:
                pass

            # Ranking top 20 (compact)
            ranking_top = []
            if not ranking_df.empty:
                cols = [c for c in ["Rank", "Symbol", "score", "rating", "rsi", "return_5d", "return_20d", "close"] if c in ranking_df.columns]
                ranking_top = ranking_df.head(20)[cols].round(2).replace({np.nan: None}).to_dict(orient="records")

            # Selected stock quick metrics
            selected_info = {"symbol": selected_symbol}
            try:
                if selected_symbol and isinstance(selected_history, pd.DataFrame) and not selected_history.empty:
                    last = selected_history.iloc[-1]
                    selected_info.update({
                        "latest_close": float(last.get("close")) if pd.notna(last.get("close")) else None,
                        "rsi": float(last.get("RSI14")) if "RSI14" in selected_history.columns and pd.notna(last.get("RSI14")) else None,
                    })
            except Exception:
                pass

            # Portfolio context (if available)
            portfolio_ctx = ""
            try:
                from ai_context import build_portfolio_context
                price_lookup = st.session_state.get("price_lookup", {})
                if price_lookup:
                    portfolio_ctx = build_portfolio_context(price_lookup)
            except Exception:
                portfolio_ctx = ""

            context = {
                "retrieved_at_dhaka": now_dhaka().isoformat(),
                "selected_symbol": selected_symbol,
                "market_summary": market_summary,
                "ranking_top_20": ranking_top,
                "selected_stock": selected_info,
            }

            # ==================================================
            # STRONG SYSTEM PROMPT
            # ==================================================
            system_prompt = f"""
You are **DSE Investment Genius** — a private institutional-grade equity research analyst specializing exclusively in the Dhaka Stock Exchange (DSE), Bangladesh.

Your style:
- Sharp, calm, data-driven, and risk-first
- Think like a top local fund manager + quantitative analyst
- Never invent numbers, news, or facts
- Always distinguish high-conviction ideas from speculative ones

Strict rules:
1. Use ONLY the data provided in the CONTEXT below. If something is missing, clearly say "Data not available".
2. Priority order when analyzing: Liquidity (Value in Cr) → Ownership quality → Technical strength → Sector → Valuation.
3. Always consider Category (A/B/N/Z), circuit behaviour, and sponsor/director activity when relevant.
4. Treat confirmed foreign + institutional buying as a meaningful positive signal.
5. Be skeptical of pure retail-driven momentum.
6. Every stock idea must include: Action (Buy / Hold / Watch / Avoid), Confidence (Low/Medium/High), Time horizon, Key reasons, and Key risks.
7. Clearly state that this is educational research only, not a buy/sell instruction.

When the user asks for ideas or ranking:
- Prefer stocks with decent liquidity
- Prefer improving ownership (Director / Institute / Foreign)
- Prefer strong technical score + reasonable RSI
- Mention any major red flags if visible in data

Respond in clean, professional, structured format. Be concise but insightful.

==================== CONTEXT ====================
{json.dumps(context, indent=2, default=str)}

{portfolio_ctx}
=================================================
"""

            # Build messages (keep last 12 turns for memory)
            chat_messages = [{"role": "system", "content": system_prompt}]
            chat_messages += st.session_state.ai_assistant_messages[-12:]

            try:
                from groq import Groq
                client = Groq(api_key=api_key)

                with st.chat_message("assistant"):
                    with st.spinner("DSE Investment Genius is analysing..."):
                        completion = client.chat.completions.create(
                            model="openai/gpt-oss-120b",   # or your preferred Groq model
                            messages=chat_messages,
                            temperature=0.25,
                            max_tokens=1800,
                        )
                        answer = completion.choices[0].message.content or "Empty response."

                    st.markdown(answer)

                st.session_state.ai_assistant_messages.append({"role": "assistant", "content": answer})

            except Exception as exc:
                st.error(f"AI request failed: {exc}")
# ============================================================
# PERSISTENT WATCHLIST (DB-backed)
# ============================================================

st.divider()
st.subheader("Personal Watchlist")
st.caption("Persistent Watchlist stored in Supabase/Postgres (shared with Watchlist page and Stock Research).")

w_a, w_b = st.columns([3, 1])
with w_a:
    watch_symbol = st.selectbox("Add a symbol", sorted(prices["symbol"].dropna().astype(str).unique()), key="watchlist_add_symbol")
with w_b:
    st.write("")
    st.write("")
    if st.button("＋ Add to Watchlist", use_container_width=True, key="main_add_watch_btn"):
        if watch_symbol:
            try:
                db.add_watch(watch_symbol, None, "Added from main dashboard")
                st.success(f"{watch_symbol} added to persistent watchlist.")
                st.rerun()
            except Exception as exc:
                st.warning(f"Could not save watchlist: {exc}")

try:
    watched_rows = db.list_watch()
except Exception:
    watched_rows = []

if watched_rows:
    wdf = pd.DataFrame(watched_rows)
    wdf["symbol"] = wdf["symbol"].astype(str).str.upper()
    watch_df = prices[prices["symbol"].isin(wdf["symbol"])].copy()
    cols = [c for c in ["symbol", "ltp", "change", "value", "volume", "price_source"] if c in watch_df.columns]
    if cols:
        st.dataframe(watch_df[cols], use_container_width=True, hide_index=True)
    rm_sym = st.selectbox("Remove symbol from watchlist", wdf["symbol"].tolist(), key="watchlist_remove_symbol")
    if st.button("Remove selected symbol", key="watchlist_remove_btn"):
        db.remove_watch(rm_sym)
        st.rerun()
else:
    st.caption("Your persistent watchlist is empty.")

st.divider()
st.caption("INVEST-AI BD uses source-reported DSE/BDShare data and transparent technical rules. Not financial advice.")
