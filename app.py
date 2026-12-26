import json
import re
import math
import hmac
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
import ta

import db
from ai_context import enrich_prompt
import stock_helpers

db.init_db()

DHAKA = ZoneInfo("Asia/Dhaka")


def now_dhaka():
    return datetime.now(DHAKA)


APP_VERSION = "4.6.0"
HISTORY_DAYS = 550
DEFAULT_RANKING_LIMIT = 50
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
  --ia-bg: #081321; --ia-panel: #101f31; --ia-panel-2: #14283d;
  --ia-line: rgba(153,181,207,.18); --ia-text: #eaf1f8;
  --ia-muted: #9db0c4; --ia-cyan: #55d6d0; --ia-blue: #75a9ff;
  --ia-gold: #d8b879; --ia-green: #53d6a0;
}
.stApp { background: radial-gradient(ellipse at 8% 0%, #17334c 0%, #0b1929 38%, #07111e 100%); color: var(--ia-text); }
[data-testid="stHeader"] { background: rgba(7,17,30,.72); }
[data-testid="stSidebar"] { background: linear-gradient(180deg,#102237 0%,#0a1726 100%); border-right: 1px solid var(--ia-line); }
.block-container { max-width: 1600px; padding-top: 1.35rem; padding-bottom: 3rem; }
section[data-testid="stSidebar"] * { color: #dce8f4; }
.ia-hero { border: 1px solid rgba(117,169,255,.27); border-radius: 20px; padding: 1.45rem 1.7rem;
  background: linear-gradient(112deg,rgba(20,42,64,.97),rgba(12,29,47,.92) 58%,rgba(30,49,65,.88));
  box-shadow: 0 18px 55px rgba(0,0,0,.22); margin: .2rem 0 1.15rem 0; position: relative; overflow: hidden; }
.ia-hero:after { content:""; position:absolute; width:260px; height:260px; right:-80px; top:-145px; border:1px solid rgba(85,214,208,.23); border-radius:50%; box-shadow:0 0 0 25px rgba(85,214,208,.035),0 0 0 55px rgba(117,169,255,.025); }
.ia-kicker { color:var(--ia-cyan); letter-spacing:.19em; font-size:.69rem; font-weight:800; text-transform:uppercase; }
.ia-title { color:#f4f7fb; font-size:clamp(1.65rem,3vw,2.45rem); font-weight:800; letter-spacing:-.045em; line-height:1.12; margin:.35rem 0; }
.ia-subtitle { color:#aebfd0; font-size:.9rem; margin-top:.4rem; }
.ia-pill { display:inline-block; border:1px solid rgba(216,184,121,.45); color:#e6cc98; border-radius:99px; padding:.28rem .7rem; font-size:.68rem; letter-spacing:.08em; text-transform:uppercase; }
[data-testid="stMetric"] { background:linear-gradient(145deg,rgba(20,40,61,.96),rgba(13,29,45,.96)); border:1px solid var(--ia-line); padding: .85rem 1rem; border-radius:14px; box-shadow:0 8px 22px rgba(0,0,0,.12); }
[data-testid="stMetricLabel"] { color:#9fb3c8 !important; font-size:.78rem !important; }
[data-testid="stMetricValue"] { color:#f1f6fb !important; font-weight:750 !important; }
[data-testid="stMetricDelta"] { font-size:.75rem !important; }
.stTabs [data-baseweb="tab-list"] { gap:.4rem; border-bottom:1px solid var(--ia-line); }
.stTabs [data-baseweb="tab"] { background:rgba(16,31,49,.7); border-radius:9px 9px 0 0; padding:.55rem .95rem; }
.stTabs [aria-selected="true"] { color:var(--ia-cyan) !important; border-bottom:2px solid var(--ia-cyan) !important; }
[data-testid="stExpander"] { border:1px solid var(--ia-line); border-radius:12px; background:rgba(13,28,44,.48); }
.stButton > button, .stDownloadButton > button { border-radius:10px; border:1px solid rgba(85,214,208,.38); font-weight:650; }
.stButton > button[kind="primary"] { background:linear-gradient(100deg,#176c79,#245b91); color:white; }
[data-testid="stDataFrame"] { border:1px solid var(--ia-line); border-radius:12px; overflow:hidden; }
hr { border-color:var(--ia-line); }
h1,h2,h3 { letter-spacing:-.025em; }
@media (max-width: 760px) { .block-container {padding-left:.75rem;padding-right:.75rem;padding-top:.7rem;} .ia-hero {padding:1rem;} [data-testid="stMetric"] {padding:.65rem .7rem;} [data-testid="stDataFrame"] {font-size:.82rem;} }
</style>
<div class="ia-hero">
  <div class="ia-kicker">Bangladesh equity intelligence · Institutional research suite</div>
  <div class="ia-title">INVEST-AI <span style="color:#55d6d0">BD</span></div>
  <div style="display:flex;gap:.7rem;align-items:center;flex-wrap:wrap;margin-top:.65rem">
    <span class="ia-pill">Institutional hybrid terminal</span>
    <span class="ia-subtitle">Market analytics · Technical research · Private AI intelligence</span>
  </div>
</div>
""", unsafe_allow_html=True)

st.caption(
    f"Version {APP_VERSION} · Bangladesh equity research · "
    "For research and education; not a buy/sell instruction."
)

px.defaults.template = "plotly_dark"


# ------------------------- Utilities -------------------------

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
    out.columns = [
        str(c).strip().lower().replace(" ", "_").replace(".", "")
        for c in out.columns
    ]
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
        result["price_source"] = np.where(
            result["ltp"].notna() & result["ltp"].gt(0),
            "Current trade feed",
            "Missing / invalid",
        )
        return result
    result = main.merge(
        backup[["symbol", "ltp"]].rename(columns={"ltp": "fallback_ltp"}),
        on="symbol",
        how="outer",
    )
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
    date_candidates = [
        c for c in ["date", "datetime", "trading_date", "trade_date", "timestamp"]
        if c in df.columns
    ]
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
    max_available = sum({
        "rsi_score": 15, "macd_score": 20, "sma_score": 15,
        "sma50_score": 15, "ema_score": 15, "volume_score": 10
    }[k] for k in components)
    raw_score = sum(components.values())
    score = round((raw_score / max_available) * 100, 1) if max_available else 0
    if score >= 80:
        rating = "Strong Bullish"
    elif score >= 65:
        rating = "Bullish"
    elif score >= 50:
        rating = "Neutral"
    elif score >= 35:
        rating = "Bearish"
    else:
        rating = "Strong Bearish"
    return {
        "score": score,
        "rating": rating,
        "rsi_score": components.get("rsi_score", np.nan),
        "macd_score": components.get("macd_score", np.nan),
        "sma_score": components.get("sma_score", np.nan),
        "ema_score": components.get("ema_score", np.nan),
        "volume_score": components.get("volume_score", np.nan),
        "rsi": rsi,
        "macd": macd,
        "macd_signal": signal,
        "sma20": sma20,
        "sma50": sma50,
        "ema20": ema20,
        "ema50": ema50,
        "volume_ratio": vol_ratio,
        "latest_date": row.get("date"),
        "close": close,
        "return_5d": row.get("Return_5D", np.nan),
        "return_20d": row.get("Return_20D", np.nan),
        "volatility_20d": row.get("Volatility_20D", np.nan),
    }


def rule_based_comment(row):
    if row is None:
        return "Insufficient technical data."
    notes = []
    if pd.notna(row.get("RSI14")):
        rsi = row["RSI14"]
        if rsi >= 70:
            notes.append("RSI indicates overbought momentum.")
        elif rsi <= 30:
            notes.append("RSI indicates oversold momentum.")
        else:
            notes.append("RSI is neither overbought nor oversold.")
    if pd.notna(row.get("MACD")) and pd.notna(row.get("MACD_Signal")):
        notes.append("MACD is above its signal line." if row["MACD"] > row["MACD_Signal"] else "MACD is below its signal line.")
    if pd.notna(row.get("SMA20")):
        notes.append("Price is above SMA20." if row["close"] > row["SMA20"] else "Price is below SMA20.")
    if pd.notna(row.get("SMA50")):
        notes.append("Price is above SMA50." if row["close"] > row["SMA50"] else "Price is below SMA50.")
    return " ".join(notes) if notes else "Not enough indicator values for commentary."


def iter_detail_tables(value, prefix="Company data"):
    yield from stock_helpers.iter_detail_tables(value, prefix)


def ownership_change_columns(frame):
    aliases = {
        "Director": ("director", "sponsor", "director_sponsor"),
        "Government": ("government", "govt", "gov"),
        "Institution": ("institution", "institutional", "institute"),
        "Foreign": ("foreign",),
        "Public": ("public",),
    }
    found = {}
    for col in frame.columns:
        name = re.sub(r"[^a-z0-9]+", "_", str(col).lower()).strip("_")
        if not any(token in name for token in ("change", "delta", "diff", "movement", "increase")):
            continue
        for label, tokens in aliases.items():
            if any(token in name for token in tokens):
                found[label] = col
    return found


def extract_scalar_details(value):
    rows = []
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(item, (dict, list, tuple, pd.DataFrame)):
                rows.append({"Field": str(key).replace("_", " ").title(), "Source value": item})
            else:
                rows.extend(extract_scalar_details(item))
    elif isinstance(value, (list, tuple)):
        for item in value:
            rows.extend(extract_scalar_details(item))
    return rows


# ---------------------- BDShare import ----------------------

try:
    import bdshare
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


# ---------------------- Sidebar ----------------------

with st.sidebar:
    st.header("Settings")
    st.caption(f"BDShare: {BDSHARE_VERSION}")
    theme_mode = st.radio("Appearance", ["Dark", "Light"], horizontal=True, index=0)
    display_limit = st.selectbox("Ranking rows to display", [25, 50, 100, 200, 364, "All"], index=1)
    st.caption("Analysis always covers the full eligible DSE universe; this setting only controls visible rows.")
    min_value_lakh = st.number_input(
        "Minimum traded value (BDT lakh)",
        min_value=0.0,
        max_value=10000.0,
        value=0.0,
        step=1.0,
        help="Set to zero to disable the traded-value filter.",
    )
    freshness_days = st.slider("Maximum historical-data age (calendar days)", 1, 15, FRESHNESS_DAYS)
    exclude_mutual_funds = st.checkbox("Exclude mutual funds (symbols ending MF)", value=True)
    run_analysis = st.button(
        "🔄 Refresh market data and run analysis",
        type="primary",
        use_container_width=True,
    )
    st.caption("Data is supplied by BDShare/DSE. Check source timestamps and data quality.")

if theme_mode == "Light":
    st.markdown("""
    <style>
    .stApp {background:#f4f7fb !important;color:#182433 !important;}
    [data-testid="stHeader"] {background:rgba(255,255,255,.92) !important;}
    [data-testid="stSidebar"] {background:#eaf0f7 !important;border-right:1px solid #d4deea !important;}
    section[data-testid="stSidebar"] * {color:#24364a !important;}
    .ia-hero {background:linear-gradient(110deg,#ffffff,#edf5fb 65%,#e4f4f3) !important;border-color:#cbd9e8 !important;box-shadow:0 12px 35px rgba(31,55,80,.08) !important;}
    .ia-title {color:#14283d !important;} .ia-subtitle {color:#53677d !important;}
    [data-testid="stMetric"] {background:#ffffff !important;border:1px solid #dce5ee !important;box-shadow:0 5px 18px rgba(31,55,80,.05) !important;}
    [data-testid="stMetricLabel"] {color:#53677d !important;} [data-testid="stMetricValue"] {color:#14283d !important;}
    .stTabs [data-baseweb="tab"] {background:#edf2f7 !important;color:#24364a !important;}
    [data-testid="stExpander"] {background:#fff !important;border-color:#dce5ee !important;}
    [data-testid="stDataFrame"] {background:#fff !important;}
    h1,h2,h3,h4,p, label {color:#182433;}
    </style>
    """, unsafe_allow_html=True)

px.defaults.template = "plotly_white" if theme_mode == "Light" else "plotly_dark"

if not BDSHARE_READY:
    st.error(f"BDShare could not be imported: {BDSHARE_IMPORT_ERROR}")
    st.code("pip install -r requirements.txt")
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
        combined,
        str(status) if status is not None else "Unavailable",
        as_frame(market),
        as_frame(codes),
        {
            "main": main_error,
            "backup": backup_error,
            "status": status_error,
            "market": market_error,
            "codes": codes_error,
            "main_rows": len(as_frame(main)),
            "backup_rows": len(as_frame(backup)),
        },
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

with st.spinner("Checking DSE market feeds..."):
    prices, market_status, market_info, trading_codes, feed_diag = load_live_data()

if prices.empty:
    st.error("No live or fallback price data returned. Check the DSE feed and try again.")
    st.json(feed_diag)
    st.stop()

prices["ltp"] = to_number(prices["ltp"])
prices["price_source"] = (
    prices.get("price_source", pd.Series("Unknown", index=prices.index))
    .fillna("Unknown")
    .astype(str)
    .str.strip()
)

st.session_state["price_lookup"] = {
    str(r["symbol"]).upper(): float(r["ltp"])
    for _, r in prices.iterrows()
    if pd.notna(r["ltp"]) and float(r["ltp"]) > 0
}

positive_prices = prices[prices["ltp"].notna() & prices["ltp"].gt(0)].copy()
current_feed_prices = positive_prices[
    positive_prices["price_source"].str.lower().eq("current trade feed")
].copy()
fallback_prices = positive_prices[
    positive_prices["price_source"].str.lower().str.contains("fallback", na=False)
].copy()
missing_or_invalid_prices = len(prices) - len(positive_prices)

valid_prices = current_feed_prices.copy()
candidates = valid_prices.copy()
if exclude_mutual_funds:
    candidates = candidates[~candidates["symbol"].str.endswith("MF", na=False)].copy()

if "value" in candidates.columns:
    candidates["ranking_activity"] = to_number(candidates["value"])
else:
    candidates["ranking_activity"] = np.nan

if candidates["ranking_activity"].notna().any():
    candidates = candidates.sort_values("ranking_activity", ascending=False, na_position="last")
    ranking_method = "Traded value"
elif "volume" in candidates.columns and to_number(candidates["volume"]).notna().any():
    candidates["ranking_activity"] = to_number(candidates["volume"])
    candidates = candidates.sort_values("ranking_activity", ascending=False, na_position="last")
    ranking_method = "Volume"
else:
    candidates = candidates.sort_values("symbol")
    ranking_method = "Symbol (activity field unavailable)"

if min_value_lakh > 0 and candidates["ranking_activity"].notna().any() and ranking_method == "Traded value":
    candidates = candidates[candidates["ranking_activity"] >= min_value_lakh * 100000].copy()

selected_symbols = candidates["symbol"].dropna().drop_duplicates().tolist()

# ---------------------- 01 Market intelligence ----------------------

st.subheader("01  ·  Market intelligence")
m1, m2, m3, m4, m5 = st.columns(5)
m1.metric("Market status", market_status)
m2.metric("Listed instruments received", f"{len(prices):,}")
m3.metric("Current-feed eligible", f"{len(current_feed_prices):,}")
m4.metric("Fallback excluded", f"{len(fallback_prices):,}")
m5.metric("Full analysis universe", f"{len(selected_symbols):,}")

feed1, feed2, feed3, feed4 = st.columns(4)
feed1.metric("Main feed rows", f"{feed_diag['main_rows']:,}")
feed2.metric("Fallback feed rows", f"{feed_diag['backup_rows']:,}")
feed3.metric("Missing / invalid prices", f"{missing_or_invalid_prices:,}")
feed4.metric("Ranking method", ranking_method)

st.warning(
    "PRICE-TIME WARNING: The feed does not provide the actual exchange trade date/time. "
    "'Current trade feed' means source-labelled current feed only; it is NOT timestamp-verified. "
    "Fallback prices are excluded from ranking. Do not use these prices alone to place trades."
)

with st.expander("Live feed diagnostics", expanded=False):
    st.json(feed_diag)
    display_prices = prices[["symbol", "ltp", "price_source"]].head(50).copy()
    st.dataframe(display_prices, use_container_width=True, hide_index=True)

market_df = normalize_columns(market_info)
if not market_df.empty:
    st.subheader("DSEX  ·  Market trend")
    date_col = next((c for c in market_df.columns if c in ["date", "trading_date", "datetime"]), None)
    dsex_col = next((c for c in market_df.columns if "dsex" in c), None)
    if date_col and dsex_col:
        market_df[date_col] = pd.to_datetime(market_df[date_col], errors="coerce", dayfirst=True)
        market_df[dsex_col] = to_number(market_df[dsex_col])
        chart_df = market_df.dropna(subset=[date_col, dsex_col]).sort_values(date_col)
        if not chart_df.empty:
            fig = px.line(chart_df, x=date_col, y=dsex_col, title="DSEX index")
            fig.update_traces(line=dict(width=2.8, color="#55d6d0"), fill="tozeroy", fillcolor="rgba(85,214,208,0.08)")
            fig.update_layout(
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                margin=dict(l=12, r=12, t=55, b=12),
                height=360,
            )
            st.plotly_chart(fig, use_container_width=True)
    else:
        st.caption("Market summary returned, but DSEX/date columns could not be identified.")
        st.dataframe(market_df.head(10), use_container_width=True, hide_index=True)
else:
    st.info("Market summary history is currently unavailable.")


# ---------------------- Helper loaders for saved DB runs ----------------------

def _load_ranking_run_into_state(row):
    if not row:
        return False
    try:
        ranking_json = row.get("ranking_json") or "[]"
        ranking_df = pd.read_json(ranking_json) if ranking_json and ranking_json != "[]" else pd.DataFrame()
    except Exception:
        ranking_df = pd.DataFrame()
    try:
        diagnostics = json.loads(row.get("diagnostics_json") or "{}")
    except Exception:
        diagnostics = {}
    try:
        diag_rows = json.loads(row.get("diagnostic_rows_json") or "[]")
    except Exception:
        diag_rows = []
    st.session_state["ranking_cache"] = ranking_df
    st.session_state["diagnostics_cache"] = diagnostics
    st.session_state["diagnostic_rows_cache"] = diag_rows
    st.session_state["ranking_method_cache"] = row.get("ranking_method") or ranking_method
    st.session_state["ranking_run_at_cache"] = row.get("run_at") or ""
    st.session_state["ranking_run_id_cache"] = row.get("id")
    return True


def _load_ownership_run_into_state(row):
    if not row:
        return False
    try:
        results_json = row.get("results_json") or "[]"
        df = pd.read_json(results_json) if results_json and results_json != "[]" else pd.DataFrame()
    except Exception:
        df = pd.DataFrame()
    st.session_state["ownership_scan_df"] = df
    st.session_state["ownership_scan_run_at"] = row.get("run_at") or ""
    st.session_state["ownership_scan_run_id"] = row.get("id")
    return True


# ---------------------- 02 Technical research (on demand + persisted) ----------------------

st.subheader("02  ·  Technical research & stock ranking")

for _k, _v in [
    ("ranking_cache", None),
    ("diagnostics_cache", None),
    ("diagnostic_rows_cache", []),
    ("history_cache_state", {}),
    ("selected_symbols_cache", []),
    ("ranking_method_cache", ranking_method),
    ("ranking_run_at_cache", ""),
    ("ranking_run_id_cache", None),
]:
    if _k not in st.session_state:
        st.session_state[_k] = _v

# Auto-restore latest saved technical ranking from DB on page load
if st.session_state["ranking_cache"] is None:
    try:
        latest_saved = db.get_latest_technical_ranking_run()
        if latest_saved:
            _load_ranking_run_into_state(latest_saved)
    except Exception:
        pass

run_ranking_btn = st.button(
    "🚀 Run Technical Ranking Now (Full DSE Universe)",
    type="primary",
    use_container_width=True,
    help="Starts full historical + technical analysis. It does NOT run automatically on page load.",
)

should_run_ranking = run_analysis or run_ranking_btn
end_date = now_dhaka().date()
start_date = end_date - timedelta(days=HISTORY_DAYS)

if should_run_ranking:
    st.write(
        f"Analysing the FULL eligible universe: {len(selected_symbols)} symbols, "
        f"ordered by {ranking_method.lower()}. Historical lookback: approximately {HISTORY_DAYS} calendar days."
    )
    ranking_results = []
    diagnostics = {
        "selected": len(selected_symbols),
        "successful_analysis": 0,
        "no_historical_data": 0,
        "date_column_missing": 0,
        "invalid_dates": 0,
        "stale_historical_data": 0,
        "future_dates": 0,
        "insufficient_technical_data": 0,
        "history_errors": 0,
    }
    diagnostic_rows = []
    history_cache = {}

    progress = st.progress(0)
    status_text = st.empty()

    for i, symbol in enumerate(selected_symbols):
        status_text.write(f"Analysing {symbol} ({i + 1}/{len(selected_symbols)})")
        raw_history, history_error = load_history(
            symbol, start_date.isoformat(), end_date.isoformat()
        )
        if history_error:
            diagnostics["history_errors"] += 1
            diagnostic_rows.append({
                "Symbol": symbol,
                "Status": "History error",
                "Rows": 0,
                "Latest date": None,
                "Detail": history_error,
            })
            progress.progress((i + 1) / max(len(selected_symbols), 1))
            continue
        if raw_history.empty:
            diagnostics["no_historical_data"] += 1
            diagnostic_rows.append({
                "Symbol": symbol,
                "Status": "No historical data",
                "Rows": 0,
                "Latest date": None,
                "Detail": "No usable date/close rows",
            })
            progress.progress((i + 1) / max(len(selected_symbols), 1))
            continue

        latest_date = raw_history["date"].max()
        today_naive = pd.Timestamp(now_dhaka().date())
        if latest_date > today_naive:
            diagnostics["future_dates"] += 1
            diagnostic_rows.append({
                "Symbol": symbol,
                "Status": "Future date",
                "Rows": len(raw_history),
                "Latest date": latest_date,
                "Detail": "Future observation excluded",
            })
            progress.progress((i + 1) / max(len(selected_symbols), 1))
            continue

        age_days = (today_naive - latest_date).days
        if age_days > freshness_days:
            diagnostics["stale_historical_data"] += 1
            diagnostic_rows.append({
                "Symbol": symbol,
                "Status": "Stale history",
                "Rows": len(raw_history),
                "Latest date": latest_date,
                "Detail": f"{age_days} calendar days old",
            })
            progress.progress((i + 1) / max(len(selected_symbols), 1))
            continue

        if len(raw_history) < 50:
            diagnostics["insufficient_technical_data"] += 1
            diagnostic_rows.append({
                "Symbol": symbol,
                "Status": "Insufficient history",
                "Rows": len(raw_history),
                "Latest date": latest_date,
                "Detail": f"Only {len(raw_history)} usable rows",
            })
            progress.progress((i + 1) / max(len(selected_symbols), 1))
            continue

        technical = calculate_technical_indicators(raw_history)
        result = score_stock(technical)
        if result is None:
            diagnostics["insufficient_technical_data"] += 1
            diagnostic_rows.append({
                "Symbol": symbol,
                "Status": "Insufficient indicators",
                "Rows": len(raw_history),
                "Latest date": latest_date,
                "Detail": "Unable to calculate score",
            })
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
        result["History Age (days)"] = age_days
        ranking_results.append(result)
        diagnostic_rows.append({
            "Symbol": symbol,
            "Status": "Successful analysis",
            "Rows": len(raw_history),
            "Latest date": latest_date,
            "Detail": f"Score {result['score']}",
        })
        progress.progress((i + 1) / max(len(selected_symbols), 1))

    progress.empty()
    status_text.empty()

    ranking = pd.DataFrame(ranking_results)
    if not ranking.empty:
        ranking = ranking.sort_values(
            ["score", "Traded Value"], ascending=[False, False], na_position="last"
        ).reset_index(drop=True)
        ranking.insert(0, "Rank", np.arange(1, len(ranking) + 1))

    run_at_str = now_dhaka().strftime("%Y-%m-%d %H:%M:%S")
    st.session_state["ranking_cache"] = ranking
    st.session_state["diagnostics_cache"] = diagnostics
    st.session_state["diagnostic_rows_cache"] = diagnostic_rows
    st.session_state["history_cache_state"] = history_cache
    st.session_state["selected_symbols_cache"] = selected_symbols
    st.session_state["ranking_method_cache"] = ranking_method
    st.session_state["ranking_run_at_cache"] = run_at_str

    try:
        new_id = db.save_technical_ranking_run(
            run_at=run_at_str,
            ranking_method=ranking_method,
            selected_count=len(selected_symbols),
            successful_count=diagnostics.get("successful_analysis", 0),
            diagnostics=diagnostics,
            diagnostic_rows=diagnostic_rows,
            ranking_df=ranking,
        )
        st.session_state["ranking_run_id_cache"] = new_id
        st.success(f"✅ Technical ranking completed & saved to database at **{run_at_str}** (Dhaka time).")
    except Exception as exc:
        st.warning(f"Ranking completed but could not save to database: {exc}")

ranking = st.session_state["ranking_cache"]
diagnostics = st.session_state["diagnostics_cache"]
diagnostic_rows = st.session_state["diagnostic_rows_cache"]
history_cache = st.session_state["history_cache_state"]
selected_symbols = st.session_state["selected_symbols_cache"]
ranking_method = st.session_state["ranking_method_cache"]
ranking_run_at = st.session_state.get("ranking_run_at_cache", "")

if ranking is None:
    st.info(
        "Technical ranking has not been run or saved yet. "
        "Click **🚀 Run Technical Ranking Now** above to run full DSE analysis."
    )
else:
    if ranking_run_at:
        st.info(f"📅 Previous completed technical ranking generated at: **{ranking_run_at}** (Dhaka time).")

    st.markdown("#### Historical data diagnostics")
    dcols = st.columns(6)
    dcols[0].metric("Successful analysis", diagnostics.get("successful_analysis", 0))
    dcols[1].metric("No history", diagnostics.get("no_historical_data", 0))
    dcols[2].metric("Stale history", diagnostics.get("stale_historical_data", 0))
    dcols[3].metric("Future dates", diagnostics.get("future_dates", 0))
    dcols[4].metric("Insufficient data", diagnostics.get("insufficient_technical_data", 0))
    dcols[5].metric("History errors", diagnostics.get("history_errors", 0))

    with st.expander("Full diagnostics report", expanded=False):
        st.json(diagnostics)
        diagnostic_df = pd.DataFrame(diagnostic_rows)
        if not diagnostic_df.empty:
            st.dataframe(diagnostic_df, use_container_width=True, hide_index=True)
            st.download_button(
                "Download diagnostics CSV",
                diagnostic_df.to_csv(index=False).encode("utf-8-sig"),
                file_name="invest_ai_bd_diagnostics.csv",
                mime="text/csv",
            )

    if ranking.empty:
        st.warning(
            "No stocks passed the historical freshness and technical-data checks. "
            "Do not relax filters blindly; inspect the diagnostics report first."
        )
    else:
        visible_cols = [
            "Rank", "Symbol", "score", "rating", "rsi", "return_5d", "return_20d",
            "LTP", "Traded Value", "Volume", "History Rows", "History Age (days)",
        ]
        visible_cols = [c for c in visible_cols if c in ranking.columns]
        visible_ranking = ranking if display_limit == "All" else ranking.head(int(display_limit))
        st.dataframe(
            visible_ranking[visible_cols].rename(columns={
                "score": "Score", "rating": "Rating", "rsi": "RSI",
                "return_5d": "5D Return %", "return_20d": "20D Return %",
            }),
            use_container_width=True,
            hide_index=True,
        )
        st.download_button(
            "⬇️ Download full stock ranking CSV",
            ranking.to_csv(index=False).encode("utf-8-sig"),
            file_name=f"invest_ai_bd_ranking_{now_dhaka().date().isoformat()}.csv",
            mime="text/csv",
        )

    with st.expander("🕘 Previous saved technical ranking runs", expanded=False):
        try:
            runs = db.list_technical_ranking_runs(15)
        except Exception as exc:
            runs = []
            st.caption(f"Could not list previous runs: {exc}")
        if runs:
            run_df = pd.DataFrame(runs)
            st.dataframe(run_df, use_container_width=True, hide_index=True)
            options = {
                f"#{r['id']} · {r['run_at']} · {r.get('successful_count', '')} stocks": r["id"]
                for r in runs
            }
            selected_label = st.selectbox(
                "Load a previous technical ranking run",
                list(options.keys()),
                key="load_prev_ranking_run_select",
            )
            if st.button("Load selected technical ranking run", key="load_prev_ranking_run_btn"):
                row = db.get_technical_ranking_run_by_id(options[selected_label])
                if _load_ranking_run_into_state(row):
                    st.success(f"Loaded ranking from {row.get('run_at')}")
                    st.rerun()
        else:
            st.caption("No saved technical ranking runs yet.")

# ---------------------- 03 Instrument research ----------------------

st.subheader("03  ·  Instrument research")
available_symbols = sorted(set(prices["symbol"].dropna().astype(str).tolist()))
default_symbol = (
    ranking.iloc[0]["Symbol"]
    if isinstance(ranking, pd.DataFrame) and not ranking.empty
    else (available_symbols[0] if available_symbols else "")
)
selected_symbol = st.selectbox(
    "Select DSE trading symbol",
    available_symbols,
    index=available_symbols.index(default_symbol) if default_symbol in available_symbols else 0,
)

if selected_symbol:
    selected_history = history_cache.get(selected_symbol)
    if selected_history is None:
        with st.spinner(f"Loading detailed history for {selected_symbol}..."):
            raw, err = load_history(selected_symbol, start_date.isoformat(), end_date.isoformat())
            selected_history = calculate_technical_indicators(raw) if not raw.empty else pd.DataFrame()
        if err:
            st.warning(err)

    if selected_history is not None and not selected_history.empty:
        last = selected_history.iloc[-1]
        selected_score = score_stock(selected_history)
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Latest close", f"{last['close']:.2f}")
        c2.metric("RSI (14)", f"{last['RSI14']:.2f}" if pd.notna(last.get("RSI14")) else "N/A")
        c3.metric("MACD", f"{last['MACD']:.3f}" if pd.notna(last.get("MACD")) else "N/A")
        c4.metric("Technical score", f"{selected_score['score']:.1f}/100" if selected_score else "N/A")

        st.write(rule_based_comment(last))
        st.caption(
            f"Latest historical observation: {pd.Timestamp(last['date']).date()} · "
            f"{len(selected_history)} rows"
        )

        tab_line, tab_candle = st.tabs(["Line chart (MAs)", "Candlestick + Volume (StockNow style)"])
        with tab_line:
            price_fig = go.Figure()
            price_fig.add_trace(go.Scatter(x=selected_history["date"], y=selected_history["close"], name="Close"))
            for col in ["SMA20", "SMA50", "EMA20", "EMA50"]:
                if col in selected_history:
                    price_fig.add_trace(go.Scatter(x=selected_history["date"], y=selected_history[col], name=col))
            price_fig.update_layout(
                title=f"{selected_symbol} · Price & moving averages",
                xaxis_title="Date",
                yaxis_title="BDT",
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                margin=dict(l=12, r=12, t=55, b=12),
                height=390,
            )
            st.plotly_chart(price_fig, use_container_width=True)
        with tab_candle:
            stock_helpers.render_candlestick(selected_symbol, selected_history)

        rsi_fig = px.line(selected_history, x="date", y="RSI14", title="RSI (14)")
        rsi_fig.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", height=300)
        rsi_fig.add_hline(y=70, line_dash="dash")
        rsi_fig.add_hline(y=30, line_dash="dash")
        st.plotly_chart(rsi_fig, use_container_width=True)

        macd_fig = go.Figure()
        macd_fig.add_trace(go.Scatter(x=selected_history["date"], y=selected_history["MACD"], name="MACD"))
        macd_fig.add_trace(go.Scatter(x=selected_history["date"], y=selected_history["MACD_Signal"], name="Signal"))
        macd_fig.add_trace(go.Bar(x=selected_history["date"], y=selected_history["MACD_Histogram"], name="Histogram"))
        macd_fig.update_layout(title="MACD", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", height=300)
        st.plotly_chart(macd_fig, use_container_width=True)

        st.markdown("**Recent technical indicators**")
        indicator_cols = [
            "date", "close", "SMA20", "SMA50", "EMA20", "EMA50", "RSI14",
            "MACD", "MACD_Signal", "MACD_Histogram", "BB_Upper", "BB_Lower",
            "volume", "Volume_SMA20", "Volume_Ratio",
        ]
        indicator_cols = [c for c in indicator_cols if c in selected_history.columns]
        st.dataframe(
            selected_history[indicator_cols].tail(15).sort_values("date", ascending=False),
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("No usable historical data for this symbol.")

    with st.expander("StockNow-style Fundamentals, Profile, Shareholding & Price Table", expanded=False):
        pe_df, pe_error = load_pe_data()
        pe_norm = normalize_columns(pe_df)
        details, details_error = load_company_details(selected_symbol)

        if details_error:
            st.caption(f"Company details unavailable: {details_error}")
        elif details is not None:
            stock_helpers.render_fundamentals(
                details,
                pe_norm if not pe_norm.empty else None,
                selected_symbol,
                selected_history,
            )
            stock_helpers.render_shareholding(details)

        if selected_history is not None and not selected_history.empty:
            stock_helpers.render_price_table(selected_history, 90)
            stock_helpers.render_seasonality(selected_history)

        if details is not None:
            with st.expander("Raw provider company details", expanded=False):
                scalar_rows = extract_scalar_details(details)
                if scalar_rows:
                    st.dataframe(pd.DataFrame(scalar_rows), use_container_width=True, hide_index=True)
                for section_name, section_df in iter_detail_tables(details):
                    st.write(section_name)
                    st.dataframe(section_df, use_container_width=True, hide_index=True)


# ---------------------- 04 Ownership scanner (persisted + timestamped) ----------------------

st.divider()
st.subheader("04 · Shareholding movement scanner")
st.caption(
    "Scans company shareholding tables for changes between the two latest "
    "reported dates. Positive changes in director, government, institutional "
    "and foreign holdings are treated as positive; public holding change is "
    "displayed but not scored."
)

if "ownership_scan_df" not in st.session_state:
    st.session_state["ownership_scan_df"] = None
if "ownership_scan_run_at" not in st.session_state:
    st.session_state["ownership_scan_run_at"] = ""
if "ownership_scan_run_id" not in st.session_state:
    st.session_state["ownership_scan_run_id"] = None

# Auto-restore latest saved ownership scan from DB on page load
if st.session_state["ownership_scan_df"] is None:
    try:
        latest_own = db.get_latest_ownership_scan_run()
        if latest_own:
            _load_ownership_run_into_state(latest_own)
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
        ownership_df = pd.DataFrame(ownership_rows)
        ownership_df = ownership_df.sort_values(
            ["Core positive count", "Symbol"], ascending=[False, True]
        ).reset_index(drop=True)
        ownership_df.insert(0, "Rank", np.arange(1, len(ownership_df) + 1))
        run_at_str = now_dhaka().strftime("%Y-%m-%d %H:%M:%S")
        display_df = ownership_df.drop(columns=["Core positive count"], errors="ignore")
        st.session_state["ownership_scan_df"] = display_df
        st.session_state["ownership_scan_run_at"] = run_at_str
        try:
            new_id = db.save_ownership_scan_run(
                run_at_str,
                ownership_df["Symbol"].nunique(),
                len(ownership_df),
                display_df,
            )
            st.session_state["ownership_scan_run_id"] = new_id
        except Exception as exc:
            st.warning(f"Scan completed but could not save to database: {exc}")
        st.rerun()
    else:
        st.warning(
            "No shareholding tables with at least two date rows were found. "
            "Some companies may only publish a single-period snapshot; run the "
            "scan again after the next disclosure."
        )

own_df = st.session_state.get("ownership_scan_df")
own_run_at = st.session_state.get("ownership_scan_run_at", "")

if isinstance(own_df, pd.DataFrame) and not own_df.empty:
    if own_run_at:
        st.info(f"📅 Last completed shareholding movement scan: **{own_run_at}** (Dhaka time).")
    st.success(f"Showing saved shareholding movement scan ({len(own_df)} rows).")
    st.dataframe(own_df, use_container_width=True, hide_index=True)
    st.download_button(
        "Download ownership movement scan CSV",
        own_df.to_csv(index=False).encode("utf-8-sig"),
        file_name=f"invest_ai_bd_ownership_changes_{now_dhaka().date().isoformat()}.csv",
        mime="text/csv",
        key="download_ownership_saved",
    )

    with st.expander("🕘 Previous saved ownership scans", expanded=False):
        try:
            own_runs = db.list_ownership_scan_runs(15)
        except Exception as exc:
            own_runs = []
            st.caption(f"Could not list previous scans: {exc}")
        if own_runs:
            st.dataframe(pd.DataFrame(own_runs), use_container_width=True, hide_index=True)
            options = {
                f"#{r['id']} · {r['run_at']} · {r.get('rows_count', '')} rows": r["id"]
                for r in own_runs
            }
            selected_label = st.selectbox(
                "Load a previous ownership scan",
                list(options.keys()),
                key="load_prev_ownership_select",
            )
            if st.button("Load selected ownership scan", key="load_prev_ownership_btn"):
                row = db.get_ownership_scan_run_by_id(options[selected_label])
                if _load_ownership_run_into_state(row):
                    st.success(f"Loaded ownership scan from {row.get('run_at')}")
                    st.rerun()
        else:
            st.caption("No saved ownership scans yet.")
else:
    st.caption("No saved ownership movement scan yet. Click the button above to run the first scan.")

# ---------------------- 05 Live market watch ----------------------

st.subheader("05  ·  Live market watch")
watch_cols = [
    c for c in ["symbol", "ltp", "change", "trade", "value", "volume", "price_source"]
    if c in valid_prices.columns
]
if watch_cols:
    movers = valid_prices.copy()
    if "change" in movers.columns:
        movers = movers.sort_values("change", ascending=False, na_position="last")
    st.dataframe(movers[watch_cols].head(30), use_container_width=True, hide_index=True)

with st.expander("DSE news and announcements", expanded=False):
    news_df, news_error = load_news()
    if news_error:
        st.info(f"News feed unavailable: {news_error}")
    elif news_df.empty:
        st.info("No news items returned by BDShare.")
    else:
        stock_helpers.render_news_cards(news_df, selected_symbol)

# ---------------------- 06 Risk & position sizing ----------------------

st.subheader("06  ·  Risk & position sizing")
st.caption("Illustrative arithmetic only. It does not determine whether a stock is suitable.")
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
    st.write(
        f"Risk budget: **৳{risk_amount:,.2f}** · "
        f"Illustrative stop: **৳{stop_price:,.2f}** · "
        f"Quantity by risk formula: **{quantity:,} shares** · "
        f"Estimated position value: **৳{quantity * entry_price:,.2f}**"
    )
    st.caption("This calculation excludes fees, slippage, liquidity limits, price gaps and exchange rules.")


# ---------------------- 07 Private AI Assistant ----------------------

def _read_app_secret(name):
    try:
        value = st.secrets.get(name, "")
        return str(value).strip() if value is not None else ""
    except Exception:
        return ""


def _ai_dataframe_records(frame, columns, limit=15):
    if not isinstance(frame, pd.DataFrame) or frame.empty:
        return []
    use_cols = [col for col in columns if col in frame.columns]
    if not use_cols:
        return []
    try:
        clean = frame[use_cols].head(limit).copy()
        return json.loads(clean.to_json(orient="records", date_format="iso"))
    except Exception:
        return []


def build_ai_market_context():
    ranking_columns = [
        "Rank", "Symbol", "score", "rating", "rsi", "macd", "macd_signal",
        "return_5d", "return_20d", "LTP", "Traded Value", "Volume",
        "History Rows", "History Age (days)", "Price Source",
    ]
    market_columns = ["symbol", "ltp", "change", "trade", "value", "volume", "price_source"]
    ranking_df = ranking if isinstance(ranking, pd.DataFrame) else pd.DataFrame()

    context = {
        "app": "INVEST-AI BD",
        "market_status_reported_by_source": str(market_status),
        "retrieved_at_dhaka": now_dhaka().isoformat(),
        "technical_ranking_generated_at": ranking_run_at,
        "price_time_warning": (
            "BDShare feed does not provide actual exchange trade date/time. "
            "Current trade feed is source-labelled only, not timestamp-verified. "
            "Fallback prices are excluded from ranking. Do not treat retrieval time as trade time."
        ),
        "feed_diagnostics": feed_diag,
        "historical_diagnostics": diagnostics if diagnostics else "Ranking not run yet in this session.",
        "ranking_method": ranking_method,
        "ranking_top_15": _ai_dataframe_records(ranking_df, ranking_columns, 15),
        "current_feed_activity_top_10": _ai_dataframe_records(
            valid_prices.sort_values("value", ascending=False, na_position="last")
            if "value" in valid_prices.columns else valid_prices,
            market_columns,
            10,
        ),
        "selected_symbol": str(selected_symbol) if selected_symbol else None,
    }

    if selected_symbol and not ranking_df.empty:
        selected_rows = ranking_df[ranking_df["Symbol"].astype(str).str.upper().eq(str(selected_symbol).upper())]
        context["selected_symbol_analysis"] = _ai_dataframe_records(selected_rows, ranking_columns, 1)
    else:
        context["selected_symbol_analysis"] = []

    selected_technical = history_cache.get(selected_symbol) if selected_symbol else None
    if isinstance(selected_technical, pd.DataFrame) and not selected_technical.empty:
        hist_cols = ["date", "close", "volume", "rsi", "macd", "macd_signal", "sma_20", "sma_50", "ema_20"]
        context["selected_symbol_recent_history"] = _ai_dataframe_records(
            selected_technical.tail(8), hist_cols, 8
        )
    else:
        context["selected_symbol_recent_history"] = []

    return context


def render_private_ai_assistant():
    st.divider()
    st.subheader("07  ·  Private AI research desk")
    st.caption(
        "Ask questions about the dashboard's ranking, technical indicators and market diagnostics. "
        "The assistant uses the current app data snapshot and does not execute trades."
    )

    api_key = _read_app_secret("GROQ_API_KEY")
    assistant_password = _read_app_secret("AI_ASSISTANT_PASSWORD")

    if not api_key or not assistant_password:
        st.warning(
            "AI assistant setup is incomplete. Add GROQ_API_KEY and AI_ASSISTANT_PASSWORD "
            "to Streamlit Cloud → App → Settings → Secrets. Never paste either secret into app.py."
        )
        return

    if "ai_assistant_authenticated" not in st.session_state:
        st.session_state.ai_assistant_authenticated = False
    if "ai_assistant_messages" not in st.session_state:
        st.session_state.ai_assistant_messages = []

    if not st.session_state.ai_assistant_authenticated:
        with st.form("ai_assistant_login_form"):
            entered_password = st.text_input(
                "Private assistant password", type="password", autocomplete="current-password"
            )
            login_clicked = st.form_submit_button("Unlock AI assistant")
        if login_clicked:
            if hmac.compare_digest(entered_password, assistant_password):
                st.session_state.ai_assistant_authenticated = True
                st.success("AI assistant unlocked for this session.")
                st.rerun()
            else:
                st.error("Incorrect password.")
        st.info("Only people with your private assistant password can use this AI feature.")
        return

    top_left, top_right = st.columns([5, 1])
    with top_left:
        st.caption("Connected to Groq · Model: openai/gpt-oss-120b · Free-plan limits apply")
    with top_right:
        if st.button("Lock assistant", key="ai_lock_button"):
            st.session_state.ai_assistant_authenticated = False
            st.session_state.ai_assistant_messages = []
            st.rerun()

    if st.button("Clear conversation", key="ai_clear_button"):
        st.session_state.ai_assistant_messages = []
        st.rerun()

    for message in st.session_state.ai_assistant_messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    user_prompt = st.chat_input("Ask about rankings, RSI, MACD, risk signals...")
    if user_prompt:
        st.session_state.ai_assistant_messages.append(
            {"role": "user", "content": user_prompt[:3000]}
        )
        with st.chat_message("user"):
            st.markdown(user_prompt[:3000])

        enriched_prompt = enrich_prompt(
            user_prompt[:3000],
            st.session_state.get("price_lookup", {}),
        )

        system_prompt = (
            "You are the private research assistant inside INVEST-AI BD, a Bangladesh DSE "
            "equity research dashboard. Answer clearly and concisely. Use ONLY the supplied "
            "dashboard context for claims about current app data. If a value is absent, say so; "
            "never invent prices, dates, indicators, company facts or news. Distinguish observed "
            "data from interpretation. IMPORTANT: the DSE feed has no actual trade timestamp; "
            "source-labelled current-feed prices are NOT timestamp-verified, and retrieval time "
            "is not trade time. State this limitation whenever discussing those prices. Fallback "
            "prices are excluded from ranking. Historical indicators are backward-looking and "
            "not predictions. Do not issue buy/sell orders, promise returns, or claim certainty. "
            "Explain relevant risks, missing data and uncertainty. Do not ask for or expose API "
            "keys, passwords, or private account credentials. This is educational research, not "
            "personalized financial advice.\n\nCURRENT DASHBOARD CONTEXT:\n"
            + json.dumps(build_ai_market_context(), ensure_ascii=False, default=str)
            + "\n\nUSER QUESTION (includes user's portfolio context when available):\n"
            + enriched_prompt
        )

        chat_messages = [{"role": "system", "content": system_prompt}]
        chat_messages.extend(st.session_state.ai_assistant_messages[-10:])

        try:
            from groq import Groq

            client = Groq(api_key=api_key)
            with st.chat_message("assistant"):
                with st.spinner("Analysing dashboard data..."):
                    completion = client.chat.completions.create(
                        model="openai/gpt-oss-120b",
                        messages=chat_messages,
                        stream=False,
                    )
                    answer = completion.choices[0].message.content or "The AI returned an empty response."
                st.markdown(answer)
            st.session_state.ai_assistant_messages.append(
                {"role": "assistant", "content": answer}
            )
        except Exception as exc:
            error_text = f"AI request failed: {type(exc).__name__}: {exc}"
            with st.chat_message("assistant"):
                st.error(error_text)
            st.session_state.ai_assistant_messages.append(
                {"role": "assistant", "content": error_text}
            )


# ---------------------- 08 Multi-model AI comparison ----------------------

AI_PROVIDERS = {
    "Groq-120B": {
        "secret": "GROQ_COMPARE_API_KEY",
        "model_secret": "GROQ_COMPARE_MODEL",
        "default_model": "openai/gpt-oss-120b",
    },
    "Groq-20B": {
        "secret": "GROQ_COMPARE_API_KEY",
        "model_secret": "GROQ_COMPARE_MODEL_2",
        "default_model": "openai/gpt-oss-20b",
    },
    "OpenRouter-Llama": {
        "secret": "OPENROUTER_API_KEY",
        "model_secret": "OPENROUTER_MODEL",
        "default_model": "meta-llama/llama-3.3-70b-instruct:free",
    },
    "OpenRouter-DeepSeek": {
        "secret": "OPENROUTER_API_KEY",
        "model_secret": "OPENROUTER_MODEL_2",
        "default_model": "deepseek/deepseek-r1:free",
    },
    "Gemini": {
        "secret": "GEMINI_API_KEY",
        "model_secret": "GEMINI_MODEL",
        "default_model": "gemini-3.5-flash-lite",
    },
}


def _secret_value(name, default=""):
    try:
        value = st.secrets.get(name, default)
        return str(value).strip() if value is not None else default
    except Exception:
        return default


def _provider_request(provider, api_key, model, prompt):
    return stock_helpers.call_provider(provider, api_key, model, prompt, timeout=90)


def _parse_model_picks(text, known_symbols):
    if not text:
        return []
    upper = str(text).upper()
    found = []
    for sym in known_symbols:
        sym_u = str(sym).upper().strip()
        if not sym_u:
            continue
        pattern = r"(?<![A-Z0-9])" + re.escape(sym_u) + r"(?![A-Z0-9])"
        m = re.search(pattern, upper)
        if m:
            found.append((m.start(), sym_u))
    found.sort(key=lambda x: x[0])
    seen = set()
    ordered = []
    for _pos, sym in found:
        if sym not in seen:
            seen.add(sym)
            ordered.append(sym)
    return ordered[:5]


def _extract_remark(text, symbol, max_len=250):
    if not text or not symbol:
        return ""
    lines = [ln.strip() for ln in str(text).splitlines() if ln.strip()]
    sym_u = str(symbol).upper()
    for i, ln in enumerate(lines):
        if sym_u in ln.upper():
            chunk = ln
            if len(chunk) < 40 and i + 1 < len(lines):
                chunk = chunk + " " + lines[i + 1]
            return re.sub(r"\s+", " ", chunk)[:max_len]
    return ""


def render_five_model_comparison():
    st.divider()
    st.subheader("08 · Multi-model AI stock research comparison")
    st.caption(
        "Each connected model reviews a compact slice of the DSE technical-ranking universe and "
        "proposes up to five candidates. Outputs are not verified facts or investment instructions."
    )

    ranking_df = ranking if isinstance(ranking, pd.DataFrame) else pd.DataFrame()
    if ranking_df.empty:
        st.info("Run technical ranking in Section 02 first.")
        return

    ready = {name: _secret_value(cfg["secret"]) for name, cfg in AI_PROVIDERS.items()}
    status_cols = st.columns(len(AI_PROVIDERS))
    for col, (name, key) in zip(status_cols, ready.items()):
        col.metric(name, "Connected" if key else "Not configured")

    missing = [name for name, key in ready.items() if not key]
    if missing:
        st.info(
            "Configure optional provider keys in Streamlit Cloud → App → Settings → Secrets. Missing: "
            + ", ".join(missing) + ". The dashboard remains fully usable without them."
        )
    st.caption(
        "The comparison is opt-in. It sends 40 ranked DSE rows with 7 columns to each connected provider "
        "to stay within free-tier token limits (Groq 8k TPM). API usage may incur charges or rate limits. "
        "No personal data is included."
    )

    if st.button("🔌 Test all provider connections", use_container_width=True):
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

    if st.button(
        "Run multi-model comparison",
        type="primary",
        disabled=not any(ready.values()),
        use_container_width=True,
    ):
        compact_cols = [
            c for c in ["Rank", "Symbol", "score", "rating", "rsi", "return_5d", "return_20d"]
            if c in ranking_df.columns
        ]
        candidate_payload = (
            ranking_df.head(40)[compact_cols]
            .round(2)
            .replace({np.nan: None})
            .to_dict(orient="records")
        )
        prompt = (
            "Review the DSE technical-ranking candidate list below and select UP TO FIVE stocks "
            "ONLY from this list. Do not invent symbols or external facts. Prioritise signal quality, "
            "liquidity and risk; if evidence is weak, say so. Return a numbered list. For each pick "
            "include: Symbol, data-based rationale, key risk, confidence (low/medium/high). Also state "
            "the number of candidate rows reviewed and that this is research, not a buy/sell instruction. "
            "Candidate data: " + json.dumps(candidate_payload, ensure_ascii=False, default=str)
        )
        outputs = {}
        progress_ai = st.progress(0)
        for idx, (name, cfg) in enumerate(AI_PROVIDERS.items(), start=1):
            key = ready[name]
            if not key:
                outputs[name] = {"status": "Not configured", "text": "API key not configured."}
            else:
                try:
                    model = _secret_value(cfg["model_secret"], cfg["default_model"])
                    answer = _provider_request(name, key, model, prompt)
                    outputs[name] = {"status": f"Completed · {model}", "text": answer}
                except Exception as exc:
                    outputs[name] = {"status": "Request failed", "text": str(exc)}
            progress_ai.progress(idx / len(AI_PROVIDERS))
        progress_ai.empty()
        st.session_state["five_model_outputs"] = outputs

    outputs = st.session_state.get("five_model_outputs", {})
    if outputs:
        for name in AI_PROVIDERS:
            result = outputs.get(name)
            if not result:
                continue
            with st.expander(
                f"{name} · {result['status']}",
                expanded=(result["status"] not in ["Not configured"]),
            ):
                st.markdown(result["text"])

        combined_text = "\n".join(
            v.get("text", "")
            for v in outputs.values()
            if v.get("status") not in ["Not configured", "Request failed"]
        )
        mentions = []
        if combined_text:
            for sym in ranking_df["Symbol"].astype(str).str.upper().unique():
                count = len(
                    re.findall(
                        r"(?<![A-Z0-9])" + re.escape(sym) + r"(?![A-Z0-9])",
                        combined_text.upper(),
                    )
                )
                if count:
                    mentions.append({"Symbol": sym, "Model mentions": count})
        if mentions:
            st.markdown("**Cross-model symbol mentions** (text matching only; not a quality score)")
            st.dataframe(
                pd.DataFrame(mentions).sort_values("Model mentions", ascending=False),
                use_container_width=True,
                hide_index=True,
            )

        known_symbols = ranking_df["Symbol"].astype(str).str.upper().tolist()
        completed = {
            name: res
            for name, res in outputs.items()
            if res and str(res.get("status", "")).startswith("Completed")
        }
        if completed:
            st.markdown("---")
            st.markdown("##### Per-model picks & individual remarks")
            rows = []
            per_model_remarks = {}
            for name, res in completed.items():
                picks = _parse_model_picks(res.get("text", ""), known_symbols)
                per_model_remarks[name] = {}
                for rank_idx, sym in enumerate(picks, start=1):
                    remark = _extract_remark(res.get("text", ""), sym)
                    per_model_remarks[name][sym] = remark
                    rows.append({
                        "Model": name,
                        "Rank": rank_idx,
                        "Symbol": sym,
                        "Remark": remark,
                    })
                if not picks:
                    rows.append({
                        "Model": name,
                        "Rank": "-",
                        "Symbol": "(no symbols detected)",
                        "Remark": "",
                    })
            if rows:
                st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

            consensus = {}
            for name, res in completed.items():
                picks = _parse_model_picks(res.get("text", ""), known_symbols)
                for sym in picks:
                    consensus.setdefault(sym, {"Symbol": sym, "Models": [], "Count": 0})
                    consensus[sym]["Models"].append(name)
                    consensus[sym]["Count"] += 1

            if consensus:
                df_cons = pd.DataFrame([
                    {
                        "Symbol": v["Symbol"],
                        "Models choosing": v["Count"],
                        "Chosen by": ", ".join(v["Models"]),
                    }
                    for v in consensus.values()
                ]).sort_values("Models choosing", ascending=False)
                st.dataframe(df_cons, use_container_width=True, hide_index=True)

                max_count = df_cons["Models choosing"].max()
                if max_count >= 2:
                    top_syms = set(df_cons[df_cons["Models choosing"] == max_count]["Symbol"])
                    st.markdown("##### Model agreement score (overlap with consensus picks)")
                    agree_rows = []
                    for name in completed:
                        picks = set(_parse_model_picks(completed[name].get("text", ""), known_symbols))
                        overlap = len(picks & top_syms)
                        agree_rows.append({
                            "Model": name,
                            "Picks": len(picks),
                            "Matches top-consensus": overlap,
                            "Agreement %": round((overlap / max(len(top_syms), 1)) * 100, 1),
                        })
                    st.dataframe(
                        pd.DataFrame(agree_rows).sort_values("Agreement %", ascending=False),
                        use_container_width=True,
                        hide_index=True,
                    )

            st.markdown("---")
            st.markdown("##### 💾 Save model picks to database (Supabase)")
            if st.button(
                "💾 Save all model picks to Supabase",
                key="save_ai_picks_button",
                use_container_width=True,
            ):
                run_id = db.save_ai_run(
                    models=",".join(completed.keys()),
                    rows_sent=min(40, len(ranking_df)),
                    note="Saved from multi-model comparison",
                )
                pred_rows = []
                for name, res in completed.items():
                    picks = _parse_model_picks(res.get("text", ""), known_symbols)
                    for idx, sym in enumerate(picks, start=1):
                        pred_rows.append({
                            "model": name,
                            "rank": idx,
                            "symbol": sym,
                            "remark": per_model_remarks.get(name, {}).get(sym, ""),
                        })
                if pred_rows:
                    today_str = now_dhaka().date().isoformat()
                    n = db.save_ai_predictions(today_str, pred_rows, run_id=run_id)
                    st.success(f"✅ Saved {n} picks for {today_str} into Supabase.")
                else:
                    st.info("Could not detect any stock symbols in model answers to save.")

            with st.expander("📜 Past saved predictions (from database)", expanded=False):
                saved = db.list_ai_predictions()
                if saved:
                    df_saved = pd.DataFrame(saved)
                    st.dataframe(df_saved, use_container_width=True, hide_index=True)
                    st.download_button(
                        "⬇️ Download saved predictions CSV",
                        df_saved.to_csv(index=False).encode("utf-8-sig"),
                        file_name=f"ai_predictions_{now_dhaka().date().isoformat()}.csv",
                        mime="text/csv",
                    )
                else:
                    st.info("No saved predictions yet.")
                runs = db.list_ai_runs()
                if runs:
                    st.markdown("**AI run history**")
                    st.dataframe(pd.DataFrame(runs), use_container_width=True, hide_index=True)


render_five_model_comparison()
render_private_ai_assistant()

# ---------------------- 09 Personal watchlist ----------------------

st.divider()
st.subheader("09 · Personal watchlist")
st.caption("Session-only watchlist: entries are not stored permanently and are cleared when the session resets. Persistent watchlist lives on the Watchlist page.")
if "user_watchlist" not in st.session_state:
    st.session_state.user_watchlist = []
wl_a, wl_b = st.columns([2, 1])
with wl_a:
    watch_symbol = st.selectbox(
        "Add a symbol",
        sorted(prices["symbol"].dropna().astype(str).unique()),
        key="watchlist_add_symbol",
    )
with wl_b:
    st.write("")
    st.write("")
    if st.button("＋ Add to watchlist", use_container_width=True):
        if watch_symbol not in st.session_state.user_watchlist:
            st.session_state.user_watchlist.append(watch_symbol)
if st.session_state.user_watchlist:
    watch_df = prices[prices["symbol"].isin(st.session_state.user_watchlist)].copy()
    cols = [c for c in ["symbol", "ltp", "change", "value", "volume", "price_source"] if c in watch_df.columns]
    st.dataframe(watch_df[cols], use_container_width=True, hide_index=True)
    if st.button("Clear watchlist"):
        st.session_state.user_watchlist = []
else:
    st.caption("Your watchlist is empty.")

st.divider()
st.caption(
    "INVEST-AI BD uses source-reported DSE/BDShare data and transparent technical rules. "
    "Historical signals can fail, data can be delayed or incomplete, and technical scores "
    "are not forecasts. Verify company disclosures, financial statements, liquidity, "
    "corporate actions and your own risk limits before making any investment decision."
)
