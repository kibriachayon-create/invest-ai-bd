import os
import json
import re
import math
import hmac
import requests
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

st.set_page_config(
    page_title="INVEST-AI BD",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

import db
import stock_helpers
import ownership
from common import bd_functions, apply_black_theme, DHAKA
from ai_context import build_portfolio_context

apply_black_theme()
db.init_db()

px.defaults.template = "plotly_dark"
APP_VERSION = "4.7.0"
HISTORY_DAYS = 550
FRESHNESS_DAYS = 5

FNS, BD_ERR = bd_functions()


def now_dhaka():
    return datetime.now(DHAKA)


def _read_app_secret(name, default=""):
    try:
        return st.secrets.get(name, default) or default
    except Exception:
        return os.getenv(name, default)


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
    fn = FNS.get(function_name)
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

    main_valid = result["ltp"].notna() & result["ltp"].gt(0)
    fallback_valid = result["fallback_ltp"].notna() & result["fallback_ltp"].gt(0)

    result["price_source"] = np.select(
        [main_valid, ~main_valid & fallback_valid],
        ["Current trade feed", "Fallback (unverified)"],
        default="Missing / invalid",
    )

    result["ltp"] = result["ltp"].where(main_valid, result["fallback_ltp"])
    result = result.drop(columns=["fallback_ltp"], errors="ignore")
    return result.drop_duplicates("symbol", keep="last")


def normalize_history(raw, symbol):
    df = as_frame(raw)
    if df.empty:
        return pd.DataFrame()

    if isinstance(df.index, pd.DatetimeIndex) or str(df.index.name).lower() in {
        "date", "datetime", "trading_date"
    }:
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
        "trading_code": "symbol",
        "code": "symbol",
        "last_trade_price": "ltp",
        "last_price": "ltp",
        "total_trade": "trade",
        "total_value": "value",
        "total_volume": "volume",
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

    return (
        df.sort_values("date")
        .drop_duplicates("date", keep="last")
        .reset_index(drop=True)
    )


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
        import ta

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
        components["rsi_score"] = (
            15 if 45 <= rsi <= 65
            else 10 if 35 <= rsi < 45 or 65 < rsi <= 75
            else 4 if rsi < 35
            else 2
        )

    macd = row.get("MACD", np.nan)
    signal = row.get("MACD_Signal", np.nan)
    if pd.notna(macd) and pd.notna(signal):
        components["macd_score"] = (
            20 if macd > signal and macd > 0
            else 14 if macd > signal
            else 6 if macd < signal and macd > 0
            else 0
        )

    sma20 = row.get("SMA20", np.nan)
    sma50 = row.get("SMA50", np.nan)

    if pd.notna(sma20):
        components["sma_score"] = 15 if close > sma20 else 3

    if pd.notna(sma50):
        components["sma50_score"] = 15 if close > sma50 else 3

    ema20 = row.get("EMA20", np.nan)
    ema50 = row.get("EMA50", np.nan)

    if pd.notna(ema20) and pd.notna(ema50):
        components["ema_score"] = (
            15 if close > ema20 and ema20 > ema50
            else 8 if close > ema20
            else 2
        )

    vol_ratio = row.get("Volume_Ratio", np.nan)
    if pd.notna(vol_ratio):
        components["volume_score"] = (
            10 if vol_ratio >= 1.5
            else 7 if vol_ratio >= 1
            else 3
        )

    if not components:
        return None

    max_available = sum(
        {
            "rsi_score": 15,
            "macd_score": 20,
            "sma_score": 15,
            "sma50_score": 15,
            "ema_score": 15,
            "volume_score": 10,
        }[k]
        for k in components
    )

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


def prepare_ownership_df(rows):
    df = pd.DataFrame(rows)
    if df.empty:
        return df

    mapping = {
        "Symbol": "symbol",
        "Latest date": "latest_date",
        "Previous date": "previous_date",
        "Director change": "director_change",
        "Govt change": "govt_change",
        "Institute change": "institute_change",
        "Foreign change": "foreign_change",
        "Public change": "public_change",
        "Director latest %": "director_latest_pct",
        "Govt latest %": "govt_latest_pct",
        "Institute latest %": "institute_latest_pct",
        "Foreign latest %": "foreign_latest_pct",
        "Public latest %": "public_latest_pct",
        "Positive core categories": "positive_core",
        "Core positive count": "core_positive_count",
        "Rank": "rank",
    }
    df = df.rename(columns={k: v for k, v in mapping.items() if k in df.columns})
    return df


def render_ownership_heatmap(rows):
    df = prepare_ownership_df(rows)
    if df.empty:
        st.info("No ownership scan data to display heatmap.")
        return

    cols = [
        ("director_change", "Director"),
        ("govt_change", "Govt"),
        ("institute_change", "Institute"),
        ("foreign_change", "Foreign"),
        ("public_change", "Public"),
    ]
    cols = [(c, label) for c, label in cols if c in df.columns]

    if not cols:
        st.warning("Heatmap columns are missing in the saved scan.")
        return

    if "rank" in df.columns:
        df = df.sort_values("rank")

    df = df.head(50)
    z = df[[c for c, _ in cols]].fillna(0).values
    x = [label for _, label in cols]
    y = df["symbol"].tolist() if "symbol" in df.columns else [str(i) for i in range(len(df))]

    fig = go.Figure(
        data=go.Heatmap(
            z=z,
            x=x,
            y=y,
            colorscale="RdYlGn",
            zmid=0,
            colorbar=dict(title="Change %", tickfont=dict(color="#e6edf3")),
            hovertemplate="<b>%{y}</b><br>%{x}: %{z:.2f}%<extra></extra>",
        )
    )

    fig.update_layout(
        title="Shareholding Change Heatmap (Top Ranked)",
        paper_bgcolor="#0b0f19",
        plot_bgcolor="#0b0f19",
        font=dict(color="#e6edf3"),
        height=max(420, 22 * len(df)),
        margin=dict(l=60, r=20, t=50, b=40),
        xaxis=dict(color="#e6edf3"),
        yaxis=dict(color="#e6edf3", autorange="reversed"),
    )

    st.plotly_chart(fig, use_container_width=True)


def render_ownership_table(rows):
    df = prepare_ownership_df(rows)
    if df.empty:
        return

    rename = {
        "rank": "Rank",
        "symbol": "Symbol",
        "latest_date": "Latest date",
        "previous_date": "Previous date",
        "director_change": "Director change",
        "govt_change": "Govt change",
        "institute_change": "Institute change",
        "foreign_change": "Foreign change",
        "public_change": "Public change",
        "positive_core": "Positive core categories",
        "core_positive_count": "Core positive count",
    }

    show_cols = [c for c in rename if c in df.columns]
    st.dataframe(
        df[show_cols].rename(columns=rename),
        use_container_width=True,
        hide_index=True,
    )


def _num(v):
    try:
        f = float(v)
        return f if f == f else 0.0
    except Exception:
        return 0.0


# ============================================================
# SIDEBAR
# ============================================================
with st.sidebar:
    st.header("Settings")
    st.caption(f"BDShare: {'ready' if not BD_ERR else BD_ERR}")

    theme_mode = st.radio(
        "Appearance",
        ["Black terminal", "Dark"],
        horizontal=True,
        index=0,
    )
    display_limit = st.selectbox(
        "Ranking rows to display",
        [25, 50, 100, 200, 364, "All"],
        index=1,
    )
    st.caption(
        "Analysis covers the full eligible DSE universe. This only changes "
        "visible rows."
    )

    min_value_lakh = st.number_input(
        "Minimum traded value (BDT lakh)",
        min_value=0.0,
        max_value=10000.0,
        value=0.0,
        step=1.0,
        help="Set to zero to disable.",
    )

    freshness_days = st.slider(
        "Maximum historical-data age (calendar days)",
        1,
        15,
        FRESHNESS_DAYS,
    )

    exclude_mutual_funds = st.checkbox(
        "Exclude mutual funds (symbols ending MF)",
        value=True,
    )

    refresh_feed_btn = st.button(
        "Refresh DSE live feed",
        type="primary",
        use_container_width=True,
    )

    st.caption(
        "Live data: BDShare/DSE current-trade feed. "
        "StockNow, Amar Stock and Chartstock are third-party sites without "
        "official APIs; this app does not scrape them."
    )

    if refresh_feed_btn:
        load_live_data.clear()
        load_history.clear()
        load_pe_data.clear()
        load_company_details.clear()
        load_news.clear()
        st.rerun()


if BD_ERR:
    st.error(f"BDShare could not be imported: {BD_ERR}")
    st.code("pip install -r requirements.txt")
    st.stop()


# ============================================================
# LIVE DATA
# ============================================================
with st.spinner("Checking DSE market feeds..."):
    prices, market_status, market_info, trading_codes, feed_diag = load_live_data()

if prices.empty:
    st.error("No live or fallback price data returned. Check the DSE feed.")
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
    candidates = candidates[
        ~candidates["symbol"].str.endswith("MF", na=False)
    ].copy()

if "value" in candidates.columns:
    candidates["ranking_activity"] = to_number(candidates["value"])
else:
    candidates["ranking_activity"] = np.nan

if candidates["ranking_activity"].notna().any():
    candidates = candidates.sort_values(
        "ranking_activity", ascending=False, na_position="last"
    )
    ranking_method = "Traded value"
elif "volume" in candidates.columns and to_number(candidates["volume"]).notna().any():
    candidates["ranking_activity"] = to_number(candidates["volume"])
    candidates = candidates.sort_values(
        "ranking_activity", ascending=False, na_position="last"
    )
    ranking_method = "Volume"
else:
    candidates = candidates.sort_values("symbol")
    ranking_method = "Symbol (activity field unavailable)"

if (
    min_value_lakh > 0
    and candidates["ranking_activity"].notna().any()
    and ranking_method == "Traded value"
):
    candidates = candidates[
        candidates["ranking_activity"] >= min_value_lakh * 100000
    ].copy()

selected_symbols = (
    candidates["symbol"].dropna().drop_duplicates().tolist()
)


# ============================================================
# MARKET INTELLIGENCE
# ============================================================
st.subheader("Market intelligence")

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
    "PRICE-TIME WARNING: The feed does not provide the actual exchange "
    "trade date/time. 'Current trade feed' means source-labelled current feed "
    "only; it is NOT timestamp-verified. Fallback prices are excluded from "
    "ranking. Do not use these prices alone to place trades."
)

st.info(
    "Data alignment: the app uses BDShare's DSE feed for consistency. "
    "StockNow, Amar Stock and Chartstock are not used because they do not "
    "offer official stable APIs for this app. Use 'Refresh DSE live feed' "
    "to force a new fetch."
)

with st.expander("Live feed diagnostics", expanded=False):
    st.json(feed_diag)

display_cols = [
    c for c in ["symbol", "ltp", "value", "volume", "price_source"]
    if c in prices.columns
]
st.dataframe(
    prices[display_cols].head(50).copy(),
    use_container_width=True,
    hide_index=True,
)


# ============================================================
# TECHNICAL RANKING
# ============================================================
st.subheader("Technical research & stock ranking")

for key, default in [
    ("ranking_cache", None),
    ("diagnostics_cache", None),
    ("diagnostic_rows_cache", []),
    ("history_cache_state", {}),
    ("selected_symbols_cache", []),
    ("ranking_method_cache", ranking_method),
]:
    if key not in st.session_state:
        st.session_state[key] = default

if st.session_state["ranking_cache"] is None:
    persisted = db.latest_technical_ranking()
    if persisted:
        persisted_df = pd.DataFrame(persisted).rename(
            columns={
                "rank": "Rank",
                "symbol": "Symbol",
                "company": "Company",
                "score": "score",
                "rating": "rating",
                "ltp": "LTP",
                "traded_value": "Traded Value",
                "volume": "Volume",
                "price_source": "Price Source",
                "rsi": "rsi",
                "return_5d": "return_5d",
                "return_20d": "return_20d",
                "close": "close",
                "latest_date": "latest_date",
                "history_rows": "History Rows",
            }
        )
        st.session_state["ranking_cache"] = persisted_df

run_ranking_btn = st.button(
    "Run Technical Ranking Now (Full DSE Universe)",
    type="primary",
    use_container_width=True,
    help=(
        "Starts full historical + technical analysis. "
        "It does NOT run automatically on page load."
    ),
)

end_date = now_dhaka().date()
start_date = end_date - timedelta(days=HISTORY_DAYS)

if run_ranking_btn:
    st.session_state["ranking_cache"] = None

    with st.spinner("Running full technical ranking. Please wait..."):
        st.write(
            f"Analysing the FULL eligible universe: {len(selected_symbols)} symbols, "
            f"ordered by {ranking_method.lower()}. "
            f"Historical lookback: about {HISTORY_DAYS} calendar days."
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
            result["Company"] = (
                live.get("name", live.get("company_name", ""))
                if isinstance(live, pd.Series)
                else ""
            )
            result["LTP"] = (
                live.get("ltp", np.nan) if isinstance(live, pd.Series) else np.nan
            )
            result["Traded Value"] = (
                live.get("value", np.nan) if isinstance(live, pd.Series) else np.nan
            )
            result["Volume"] = (
                live.get("volume", np.nan) if isinstance(live, pd.Series) else np.nan
            )
            result["Price Source"] = (
                live.get("price_source", "Historical")
                if isinstance(live, pd.Series)
                else "Historical"
            )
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
                ["score", "Traded Value"],
                ascending=[False, False],
                na_position="last",
            ).reset_index(drop=True)
            ranking.insert(0, "Rank", np.arange(1, len(ranking) + 1))

            db.save_technical_ranking(
                ranking.to_dict(orient="records"),
                run_date=end_date.isoformat(),
            )

        st.session_state["ranking_cache"] = ranking
        st.session_state["diagnostics_cache"] = diagnostics
        st.session_state["diagnostic_rows_cache"] = diagnostic_rows
        st.session_state["history_cache_state"] = history_cache
        st.session_state["selected_symbols_cache"] = selected_symbols
        st.session_state["ranking_method_cache"] = ranking_method

    st.rerun()

ranking_df = st.session_state.get("ranking_cache")

if ranking_df is not None and not ranking_df.empty:
    st.caption(
        f"Showing last saved ranking from {now_dhaka().date().isoformat()}. "
        "Click 'Run Technical Ranking Now' only when you want a fresh full scan."
    )

    if "Rank" not in ranking_df.columns:
        ranking_df.insert(0, "Rank", np.arange(1, len(ranking_df) + 1))

    limit = len(ranking_df) if display_limit == "All" else int(display_limit)

    preferred_cols = [
        "Rank", "Symbol", "Company", "score", "rating",
        "LTP", "Traded Value", "Volume", "rsi",
        "return_5d", "return_20d", "Price Source",
    ]
    show_cols = [c for c in preferred_cols if c in ranking_df.columns]

    st.dataframe(
        ranking_df[show_cols].head(limit),
        use_container_width=True,
        hide_index=True,
    )

    st.download_button(
        "Download ranking CSV",
        data=ranking_df.to_csv(index=False).encode("utf-8"),
        file_name=f"dse_technical_ranking_{date.today().isoformat()}.csv",
        mime="text/csv",
    )
else:
    st.info(
        "No saved technical ranking yet. Click 'Run Technical Ranking Now' "
        "when you want to analyse the full DSE universe."
    )

if st.session_state.get("diagnostics_cache"):
    with st.expander("Ranking diagnostics", expanded=False):
        st.json(st.session_state["diagnostics_cache"])
        if st.session_state.get("diagnostic_rows_cache"):
            st.dataframe(
                pd.DataFrame(st.session_state["diagnostic_rows_cache"]).head(300),
                use_container_width=True,
                hide_index=True,
            )


# ============================================================
# STOCK EXPLORER
# ============================================================
st.subheader("Stock research & charts")

explorer_options = []
if ranking_df is not None and not ranking_df.empty and "Symbol" in ranking_df.columns:
    explorer_options = ranking_df["Symbol"].dropna().astype(str).tolist()
if not explorer_options:
    explorer_options = selected_symbols

selected_symbol = None
selected_history = pd.DataFrame()

if explorer_options:
    selected_symbol = st.selectbox(
        "Select stock to research",
        explorer_options,
        index=0,
        key="stock_explorer_symbol",
    )

    details, detail_error = load_company_details(selected_symbol)
    pe_df, pe_error = load_pe_data()
    history, history_error = load_history(
        selected_symbol,
        (now_dhaka().date() - timedelta(days=HISTORY_DAYS)).isoformat(),
        now_dhaka().date().isoformat(),
    )
    news_df, news_error = load_news()

    selected_history = history

    profile = (
        stock_helpers.extract_profile(details)
        if details is not None
        else {}
    )
    company_name = profile.get("company_name", "") or ""

    if company_name:
        st.markdown(f"### {selected_symbol} — {company_name}")
    else:
        st.markdown(f"### {selected_symbol}")

    if detail_error:
        st.caption(f"Company details error: {detail_error}")
    if pe_error:
        st.caption(f"P/E data error: {pe_error}")
    if news_error:
        st.caption(f"News error: {news_error}")

    tab1, tab2, tab3, tab4 = st.tabs(
        ["Overview & fundamentals", "Charts & recent indicators",
         "Shareholding", "News & profile"]
    )

    with tab1:
        if details is not None:
            stock_helpers.render_fundamentals(
                details, pe_df, selected_symbol, history
            )
        else:
            st.info("No company details returned by the provider.")

    with tab2:
        if history_error:
            st.warning(f"History error: {history_error}")

        if not history.empty:
            technical = calculate_technical_indicators(history)

            stock_helpers.render_candlestick(selected_symbol, technical)

            if not technical.empty:
                last = technical.iloc[-1]

                stock_label = (
                    f"{selected_symbol} — {company_name}"
                    if company_name
                    else selected_symbol
                )

                recent = pd.DataFrame([
                    {
                        "Stock": stock_label,
                        "Symbol": selected_symbol,
                        "Company": company_name,
                        "Date": last.get("date"),
                        "Close": last.get("close"),
                        "RSI14": last.get("RSI14"),
                        "MACD": last.get("MACD"),
                        "MACD Signal": last.get("MACD_Signal"),
                        "SMA20": last.get("SMA20"),
                        "SMA50": last.get("SMA50"),
                        "EMA20": last.get("EMA20"),
                        "EMA50": last.get("EMA50"),
                        "Volume Ratio": last.get("Volume_Ratio"),
                        "Return 5D %": last.get("Return_5D"),
                        "Return 20D %": last.get("Return_20D"),
                    }
                ])

                st.markdown("##### Recent technical indicators")
                st.dataframe(
                    recent,
                    use_container_width=True,
                    hide_index=True,
                )

            stock_helpers.render_price_table(history, last_n=90)
            stock_helpers.render_seasonality(history)
        else:
            st.info("No usable historical data returned for this stock.")

    with tab3:
        stock_helpers.render_shareholding(details)

    with tab4:
        stock_helpers.render_news_cards(news_df, selected_symbol)
        if details is not None:
            stock_helpers.render_profile(details)
else:
    st.info("No symbols available for research.")


# ============================================================
# SHAREHOLDING MOVEMENT SCANNER
# ============================================================
st.subheader("Shareholding movement scanner")
st.caption(
    "Scans company shareholding tables for changes between reported periods. "
    "Positive changes in director, government, institutional and foreign "
    "holdings are treated as positive; public holding change is displayed "
    "but not scored. Results are saved to the database."
)

latest_scan_date = db.latest_ownership_scan_date()
saved_scan_rows = (
    db.list_ownership_scans(latest_scan_date) if latest_scan_date else []
)

if saved_scan_rows:
    st.caption(
        f"Latest saved scan: {latest_scan_date} — "
        f"{len(saved_scan_rows)} companies. "
        "This table is shown on page load."
    )
    render_ownership_heatmap(saved_scan_rows)
    render_ownership_table(saved_scan_rows)
else:
    st.info(
        "No saved ownership scan yet. Click the scan button once; after that "
        "the latest saved table will appear automatically on every page load."
    )

scan_btn = st.button(
    "Scan DSE universe for ownership changes",
    key="ownership_scan_button",
)

if scan_btn:
    if not selected_symbols:
        st.warning("No eligible symbols available for scanning.")
    else:
        with st.spinner("Scanning company shareholding tables..."):
            rows = []
            progress = st.progress(0)
            status_text = st.empty()

            for i, symbol in enumerate(selected_symbols):
                status_text.write(
                    f"Scanning ownership: {symbol} "
                    f"({i + 1}/{len(selected_symbols)})"
                )

                details, detail_error = load_company_details(symbol)

                if detail_error or details is None:
                    progress.progress((i + 1) / max(len(selected_symbols), 1))
                    continue

                try:
                    res = ownership.find_shareholding_changes(details)
                except Exception:
                    res = None

                if not res:
                    progress.progress((i + 1) / max(len(selected_symbols), 1))
                    continue

                changes = res.get("changes", {}) or {}
                latest_values = res.get("latest_values", {}) or {}

                core = [
                    ("director", "Director"),
                    ("govt", "Govt"),
                    ("institute", "Institute"),
                    ("foreign", "Foreign"),
                ]

                positive_core = [
                    label
                    for key, label in core
                    if _num(changes.get(key, 0)) > 0
                ]
                core_count = len(positive_core)

                positive_sum = sum(
                    _num(changes.get(key, 0))
                    for key, _ in core
                    if _num(changes.get(key, 0)) > 0
                )

                rows
