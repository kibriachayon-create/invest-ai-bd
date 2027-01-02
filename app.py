import hmac
import json
import os
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

st.set_page_config(
    page_title="INVEST-AI BD",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="collapsed",
)

import db
import stock_helpers
import ownership
from common import bd_functions, apply_black_theme, DHAKA
from ai_context import build_portfolio_context
from navigation import render_dashboard_navigation

apply_black_theme()
db.init_db()
render_dashboard_navigation()

APP_VERSION = "5.0.0"
HISTORY_DAYS = 550
FRESHNESS_DAYS = 5

FNS, BD_ERR = bd_functions()


def now_dhaka():
    return datetime.now(DHAKA)


def extract_provider_market_date(market_info):
    """Return a date only when BDShare explicitly supplies a market-date field."""
    frame = normalize_columns(as_frame(market_info))
    if frame.empty:
        return None
    date_fields = (
        "market_date", "trading_date", "trade_date",
        "last_trade_date", "date",
    )
    for field in date_fields:
        if field in frame.columns:
            parsed = pd.to_datetime(frame[field], errors="coerce", dayfirst=True).dropna()
            if not parsed.empty:
                return parsed.max().date().isoformat()
    return None


def filter_fresh_history_rows(frame, date_column, max_age_days):
    """Exclude saved research rows without a valid, non-future, fresh history date."""
    if frame is None or frame.empty or date_column not in frame.columns:
        return pd.DataFrame(), len(frame) if isinstance(frame, pd.DataFrame) else 0
    dates = pd.to_datetime(frame[date_column], errors="coerce", dayfirst=True)
    today = pd.Timestamp(now_dhaka().date())
    age = (today - dates.dt.normalize()).dt.days
    valid = dates.notna() & dates.le(today) & age.between(0, max_age_days)
    return frame.loc[valid].copy(), int((~valid).sum())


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
            df = pd.DataFrame([value])
            df.columns = [str(c) for c in df.columns]
            return df
        except Exception:
            return pd.DataFrame()
    if isinstance(value, (list, tuple)):
        try:
            df = pd.DataFrame(value)
            df.columns = [str(c) for c in df.columns]
            return df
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

    trend_signal = "Neutral"
    if pd.notna(sma20) and pd.notna(ema20):
        if close > sma20 and close > ema20 and (pd.isna(macd) or macd >= signal):
            trend_signal = "Bullish Momentum"
        elif close < sma20 and close < ema20:
            trend_signal = "Bearish Pressure"

    return {
        "score": score,
        "rating": rating,
        "Trend Signal": trend_signal,
        "rsi": rsi,
        "macd": macd,
        "macd_signal": signal,
        "sma20": sma20,
        "sma50": sma50,
        "ema20": ema20,
        "ema50": ema50,
        "volume_ratio": vol_ratio,
        "latest_date": pd.to_datetime(row.get("date")).strftime("%Y-%m-%d")
        if pd.notna(row.get("date")) else "",
        "close": close,
        "return_1d": row.get("Return_1D", np.nan),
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
        "symbol": "symbol",
        "Latest date": "latest_date",
        "latest_date": "latest_date",
        "Previous date": "previous_date",
        "previous_date": "previous_date",
        "Director change": "director_change",
        "director_change": "director_change",
        "Govt change": "govt_change",
        "govt_change": "govt_change",
        "Institute change": "institute_change",
        "institute_change": "institute_change",
        "Foreign change": "foreign_change",
        "foreign_change": "foreign_change",
        "Public change": "public_change",
        "public_change": "public_change",
        "Director latest %": "director_latest_pct",
        "director_latest_pct": "director_latest_pct",
        "Govt latest %": "govt_latest_pct",
        "govt_latest_pct": "govt_latest_pct",
        "Institute latest %": "institute_latest_pct",
        "institute_latest_pct": "institute_latest_pct",
        "Foreign latest %": "foreign_latest_pct",
        "foreign_latest_pct": "foreign_latest_pct",
        "Public latest %": "public_latest_pct",
        "public_latest_pct": "public_latest_pct",
        "Positive core categories": "positive_core",
        "positive_core": "positive_core",
        "Core positive count": "core_positive_count",
        "core_positive_count": "core_positive_count",
        "Rank": "rank",
        "rank": "rank",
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
        st.warning("Heatmap columns missing in data.")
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
        "director_change": "Director change %",
        "govt_change": "Govt change %",
        "institute_change": "Institute change %",
        "foreign_change": "Foreign change %",
        "public_change": "Public change %",
        "director_latest_pct": "Director latest %",
        "govt_latest_pct": "Govt latest %",
        "institute_latest_pct": "Institute latest %",
        "foreign_latest_pct": "Foreign latest %",
        "public_latest_pct": "Public latest %",
        "positive_core": "Positive core categories",
        "core_positive_count": "Core positive count",
    }
    show_cols = [c for c in rename if c in df.columns]
    st.dataframe(
        df[show_cols].rename(columns=rename),
        use_container_width=True,
        hide_index=True,
    )


# ============================================================
# DASHBOARD SETTINGS (embedded in the main page)
# ============================================================
with st.expander("Dashboard settings", expanded=False):
    settings_col1, settings_col2 = st.columns(2)
    with settings_col1:
        st.caption(f"BDShare: {'ready' if not BD_ERR else BD_ERR}")
        display_limit = st.selectbox(
            "Ranking rows to display",
            [50, 100, 200, 500, "All"],
            index=0,
        )
        min_value_lakh = st.number_input(
            "Minimum traded value (BDT lakh)",
            min_value=0.0,
            max_value=10000.0,
            value=0.0,
            step=1.0,
        )
    with settings_col2:
        freshness_days = st.slider(
            "Maximum historical-data age (calendar days)",
            1, 5, FRESHNESS_DAYS,
            help="Research rankings exclude history older than five calendar days.",
        )
        exclude_mutual_funds = st.checkbox(
            "Exclude mutual funds (symbols ending MF)",
            value=False,
        )
        refresh_feed_btn = st.button(
            "Refresh DSE live feed",
            type="primary",
            use_container_width=True,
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
    st.stop()


# ============================================================
# LIVE DATA
# ============================================================
with st.spinner("Checking DSE market feeds..."):
    prices, market_status, market_info, trading_codes, feed_diag = load_live_data()

if prices.empty:
    st.error("No live or fallback price data returned. DSE prices are unavailable; no rankings or recommendations can be generated.")
    with st.expander("Provider diagnostics", expanded=True):
        st.write({
            "Current trade feed error": feed_diag.get("main") or "No rows returned",
            "Fallback feed error": feed_diag.get("backup") or "No rows returned",
            "Market status error": feed_diag.get("status") or "None",
            "Market information error": feed_diag.get("market") or "None",
            "Trading-code error": feed_diag.get("codes") or "None",
        })
    st.stop()

prices["ltp"] = to_number(prices["ltp"])
prices["price_source"] = (
    prices.get("price_source", pd.Series("Unknown", index=prices.index))
    .fillna("Unknown")
    .astype(str)
    .str.strip()
)

positive_prices = prices[prices["ltp"].notna() & prices["ltp"].gt(0)].copy()
if positive_prices.empty:
    st.error("The provider returned rows, but none contains a valid positive price. Market values are unavailable.")
    st.stop()

current_feed_prices = positive_prices[
    positive_prices["price_source"].str.lower().eq("current trade feed")
].copy()
if current_feed_prices.empty:
    st.warning("No verified current-trade prices are available. Fallback prices are shown for diagnostics only; recommendations and trusted portfolio marks are disabled.")

# Portfolio context and AI calculations receive only current-feed prices.
# Fallback prices remain visible as unverified diagnostics, never as trusted marks.
st.session_state["price_lookup"] = {
    str(r["symbol"]).upper(): float(r["ltp"])
    for _, r in current_feed_prices.iterrows()
    if pd.notna(r["ltp"]) and float(r["ltp"]) > 0
}
fallback_prices = positive_prices[
    positive_prices["price_source"].str.lower().str.contains("fallback", na=False)
].copy()

candidates = current_feed_prices.copy()
if exclude_mutual_funds:
    candidates = candidates[~candidates["symbol"].str.endswith("MF", na=False)].copy()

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
    ranking_method = "Symbol"

if (
    min_value_lakh > 0
    and candidates["ranking_activity"].notna().any()
    and ranking_method == "Traded value"
):
    candidates = candidates[
        candidates["ranking_activity"] >= min_value_lakh * 100000
    ].copy()

selected_symbols = candidates["symbol"].dropna().drop_duplicates().tolist()


# ============================================================
# MARKET INTELLIGENCE (No raw live feed table)
# ============================================================
st.subheader("Market Intelligence")

m1, m2, m3, m4, m5 = st.columns(5)
m1.metric("Provider market status", market_status or "Unavailable")
m2.metric("Listed instruments", f"{len(prices):,}")
m3.metric("Current-feed eligible", f"{len(current_feed_prices):,}")
m4.metric("Fallback / unverified", f"{len(fallback_prices):,}")
m5.metric("Analysis universe", f"{len(selected_symbols):,}")

provider_market_date = extract_provider_market_date(market_info)
feed_retrieved_at = now_dhaka()
market_date_label = provider_market_date or "Not supplied by provider"
st.caption(
    f"Provider-reported market date: {market_date_label} · "
    f"Feed retrieved: {feed_retrieved_at.strftime('%d %b %Y, %I:%M:%S %p')} Dhaka time. "
    "Retrieval time is not represented as the exchange trading date."
)

with st.expander("Live feed diagnostics", expanded=False):
    st.write({
        "Current trade feed rows": feed_diag.get("main_rows", 0),
        "Fallback feed rows": feed_diag.get("backup_rows", 0),
        "Current feed error": feed_diag.get("main") or "None",
        "Fallback feed error": feed_diag.get("backup") or "None",
        "Market status error": feed_diag.get("status") or "None",
        "Market information error": feed_diag.get("market") or "None",
    })

st.info(
    "Only positive prices from the current trade feed enter technical rankings. "
    "Fallback prices remain separately labelled and are not treated as verified trading prices."
)


# ============================================================
# TECHNICAL RESEARCH & STOCK RANKING
# ============================================================
st.subheader("Technical Research & Stock Ranking")

for key, default in [
    ("ranking_cache", None),
    ("watchlist_results_cache", None),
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
        persisted_df, stale_saved_count = filter_fresh_history_rows(
            persisted_df, "latest_date", FRESHNESS_DAYS
        )
        st.session_state["stale_saved_ranking_count"] = stale_saved_count
        st.session_state["ranking_cache"] = persisted_df

if st.session_state["watchlist_results_cache"] is None:
    w_persisted = db.list_watchlist_rankings()
    if w_persisted:
        watch_saved_df = pd.DataFrame(w_persisted).rename(
            columns={
                "symbol": "Symbol",
                "company": "Company",
                "updated_at": "Updated",
                "score": "score",
                "rating": "rating",
                "ltp": "LTP",
                "traded_value": "Traded Value",
                "volume": "Volume",
                "price_source": "Price Source",
                "rsi": "RSI14",
                "macd": "MACD",
                "macd_signal": "MACD Signal",
                "sma20": "SMA20",
                "sma50": "SMA50",
                "ema20": "EMA20",
                "ema50": "EMA50",
                "volume_ratio": "Volume Ratio",
                "return_5d": "Return 5D %",
                "return_20d": "Return 20D %",
                "volatility_20d": "Volatility 20D %",
                "close": "Close",
                "latest_date": "Latest Date",
                "history_rows": "History Rows",
            }
        )
        watch_saved_df, stale_watch_count = filter_fresh_history_rows(
            watch_saved_df, "Latest Date", FRESHNESS_DAYS
        )
        st.session_state["stale_saved_watchlist_count"] = stale_watch_count
        st.session_state["watchlist_results_cache"] = watch_saved_df

st.caption(
    "Full-universe technical analysis is NOT executed automatically on page load. "
    "It displays only saved rows with a valid history date within the freshness limit. "
    f"Historical freshness limit: {FRESHNESS_DAYS} calendar days by default."
)
stale_saved_count = st.session_state.get("stale_saved_ranking_count", 0)
if stale_saved_count:
    st.warning(f"{stale_saved_count:,} saved ranking rows were hidden because their history date was missing, future-dated or older than {FRESHNESS_DAYS} days.")

saved_diag = st.session_state.get("ranking_diagnostics")
if saved_diag:
    st.caption(
        "Last scan data quality · "
        + " · ".join(f"{k.replace('_', ' ').title()}: {v:,}" for k, v in saved_diag.items())
    )
    latest_valid_date = st.session_state.get("latest_valid_history_date")
    st.caption(f"Latest validated history date in last scan: {latest_valid_date or 'Unavailable'}")

run_ranking_btn = st.button(
    "Run Full Universe Technical Analysis (All Companies)",
    type="primary",
    use_container_width=True,
)

end_date = now_dhaka().date()
start_date = end_date - timedelta(days=HISTORY_DAYS)

if run_ranking_btn:
    st.session_state["ranking_cache"] = None
    history_diag = {
        "attempted": 0,
        "valid": 0,
        "provider_error": 0,
        "empty_or_invalid_history": 0,
        "insufficient_history": 0,
        "future_dated": 0,
        "stale": 0,
        "no_technical_score": 0,
    }
    latest_valid_history_date = None
    with st.spinner(f"Analyzing all {len(selected_symbols)} symbols..."):
        ranking_results = []
        progress = st.progress(0)
        status_text = st.empty()

        for i, symbol in enumerate(selected_symbols):
            history_diag["attempted"] += 1
            status_text.write(f"Analyzing {symbol} ({i + 1}/{len(selected_symbols)})")

            raw_history, history_error = load_history(
                symbol, start_date.isoformat(), end_date.isoformat()
            )
            if history_error:
                history_diag["provider_error"] += 1
                progress.progress((i + 1) / max(len(selected_symbols), 1))
                continue
            if raw_history is None or raw_history.empty or not {"date", "close"}.issubset(raw_history.columns):
                history_diag["empty_or_invalid_history"] += 1
                progress.progress((i + 1) / max(len(selected_symbols), 1))
                continue

            raw_history = raw_history.copy()
            raw_history["date"] = pd.to_datetime(raw_history["date"], errors="coerce")
            raw_history["close"] = to_number(raw_history["close"])
            raw_history = raw_history.dropna(subset=["date", "close"])
            raw_history = raw_history[raw_history["close"].gt(0)].sort_values("date")
            if raw_history.empty:
                history_diag["empty_or_invalid_history"] += 1
                progress.progress((i + 1) / max(len(selected_symbols), 1))
                continue
            if len(raw_history) < 20:
                history_diag["insufficient_history"] += 1
                progress.progress((i + 1) / max(len(selected_symbols), 1))
                continue

            latest_date = raw_history["date"].max().normalize()
            today_ts = pd.Timestamp(now_dhaka().date())
            if latest_date > today_ts:
                history_diag["future_dated"] += 1
                progress.progress((i + 1) / max(len(selected_symbols), 1))
                continue
            age_days = (today_ts - latest_date).days
            if age_days > freshness_days:
                history_diag["stale"] += 1
                progress.progress((i + 1) / max(len(selected_symbols), 1))
                continue

            history_diag["valid"] += 1
            if latest_valid_history_date is None or latest_date > latest_valid_history_date:
                latest_valid_history_date = latest_date

            technical = calculate_technical_indicators(raw_history)
            result = score_stock(technical)
            if result is None:
                history_diag["no_technical_score"] += 1
                progress.progress((i + 1) / max(len(selected_symbols), 1))
                continue

            live_row = candidates[candidates["symbol"].eq(symbol)]
            live = live_row.iloc[0] if not live_row.empty else pd.Series(dtype=object)

            # BDShare current trade 'value' is in BDT million; convert to Crore (/10)
            raw_val = live.get("value", np.nan) if not live.empty else np.nan
            val_cr = float(raw_val) / 10.0 if pd.notna(raw_val) else np.nan

            result["Symbol"] = symbol
            result["Company"] = str(
                live.get("name", live.get("company_name", "")) if not live.empty else ""
            )
            result["LTP"] = live.get("ltp", np.nan) if not live.empty else np.nan
            result["Traded Value (Cr)"] = val_cr
            result["Volume"] = live.get("volume", np.nan) if not live.empty else np.nan
            result["Price Source"] = live.get("price_source", "Current trade feed") if not live.empty else "Current trade feed"
            result["History Rows"] = len(raw_history)
            result["History Age (days)"] = age_days
            ranking_results.append(result)

            progress.progress((i + 1) / max(len(selected_symbols), 1))

        progress.empty()
        status_text.empty()
        st.session_state["ranking_diagnostics"] = history_diag
        st.session_state["latest_valid_history_date"] = (
            latest_valid_history_date.date().isoformat()
            if latest_valid_history_date is not None else None
        )

        if ranking_results:
            ranking = pd.DataFrame(ranking_results)
            ranking = ranking.sort_values(
                ["score", "Traded Value (Cr)"],
                ascending=[False, False],
                na_position="last",
            ).reset_index(drop=True)
            ranking.insert(0, "Rank", np.arange(1, len(ranking) + 1))

            to_db = ranking.rename(
                columns={"Traded Value (Cr)": "Traded Value"}
            ).to_dict(orient="records")
            db.save_technical_ranking(to_db, run_date=end_date.isoformat())
            st.session_state["ranking_cache"] = ranking
        else:
            st.warning("No stocks passed historical/technical filters.")

    st.rerun()

ranking_df = st.session_state.get("ranking_cache")

if ranking_df is not None and not ranking_df.empty:
    if "Rank" not in ranking_df.columns:
        ranking_df.insert(0, "Rank", np.arange(1, len(ranking_df) + 1))

    limit = len(ranking_df) if display_limit == "All" else int(display_limit)

    preferred_cols = [
        "Rank", "Symbol", "Company", "score", "rating", "Trend Signal",
        "LTP", "Traded Value (Cr)", "Traded Value", "Volume", "Price Source",
        "rsi", "macd", "macd_signal", "sma20", "sma50", "ema20", "ema50",
        "volume_ratio", "return_1d", "return_5d", "return_20d", "volatility_20d",
        "close", "latest_date", "History Rows",
    ]
    show_cols = [c for c in preferred_cols if c in ranking_df.columns]

    st.dataframe(
        ranking_df[show_cols].head(limit),
        use_container_width=True,
        hide_index=True,
    )

    st.download_button(
        "Download full ranking CSV",
        data=ranking_df.to_csv(index=False).encode("utf-8"),
        file_name=f"dse_technical_ranking_{date.today().isoformat()}.csv",
        mime="text/csv",
    )

    # ---------- Watchlist Selection & Watchlist Table Below ----------
    st.markdown("### Watchlist (Select from Ranking & Re-analyze)")
    all_syms = ranking_df["Symbol"].dropna().astype(str).tolist()
    current_watch_syms = [w["symbol"] for w in db.list_watch()]

    selected_watch = st.multiselect(
        "Select companies from the ranking above to add to Watchlist",
        options=all_syms,
        default=[s for s in current_watch_syms if s in all_syms],
        key="watchlist_multiselect",
    )

    wc1, wc2 = st.columns(2)
    with wc1:
        save_watch_btn = st.button(
            "Save Watchlist Selection",
            use_container_width=True,
        )
    with wc2:
        reanalyze_watch_btn = st.button(
            "Re-analyze Watchlist Stocks Only",
            type="primary",
            use_container_width=True,
        )

    if save_watch_btn:
        n = db.set_watchlist_symbols(selected_watch)
        st.success(f"Saved {n} companies to Watchlist.")

    if reanalyze_watch_btn:
        if not selected_watch:
            st.warning("Select at least one stock for Watchlist first.")
        else:
            db.set_watchlist_symbols(selected_watch)
            with st.spinner("Re-analyzing Watchlist stocks..."):
                w_rows = []
                for sym in selected_watch:
                    raw_history, history_error = load_history(
                        sym, start_date.isoformat(), end_date.isoformat()
                    )
                    if history_error or raw_history is None or raw_history.empty:
                        continue
                    if not {"date", "close"}.issubset(raw_history.columns):
                        continue
                    raw_history = raw_history.copy()
                    raw_history["date"] = pd.to_datetime(raw_history["date"], errors="coerce")
                    raw_history["close"] = to_number(raw_history["close"])
                    raw_history = raw_history.dropna(subset=["date", "close"])
                    raw_history = raw_history[raw_history["close"].gt(0)].sort_values("date")
                    if len(raw_history) < 20:
                        continue
                    watch_latest_date = raw_history["date"].max().normalize()
                    watch_age_days = (pd.Timestamp(now_dhaka().date()) - watch_latest_date).days
                    if watch_latest_date > pd.Timestamp(now_dhaka().date()) or watch_age_days > freshness_days:
                        continue
                    technical = calculate_technical_indicators(raw_history)
                    result = score_stock(technical)
                    if result is None:
                        continue
                    live_row = candidates[candidates["symbol"].eq(sym)]
                    live = live_row.iloc[0] if not live_row.empty else pd.Series(dtype=object)
                    raw_val = live.get("value", np.nan) if not live.empty else np.nan
                    val_cr = float(raw_val) / 10.0 if pd.notna(raw_val) else np.nan

                    result["Symbol"] = sym
                    result["Company"] = str(
                        live.get("name", live.get("company_name", "")) if not live.empty else ""
                    )
                    result["LTP"] = live.get("ltp", np.nan) if not live.empty else np.nan
                    result["Traded Value"] = val_cr
                    result["Volume"] = live.get("volume", np.nan) if not live.empty else np.nan
                    result["Price Source"] = live.get("price_source", "Current trade feed") if not live.empty else "Current trade feed"
                    result["History Rows"] = len(raw_history)
                    w_rows.append(result)

                if w_rows:
                    w_df = pd.DataFrame(w_rows).sort_values("score", ascending=False).reset_index(drop=True)
                    w_df.insert(0, "Rank", np.arange(1, len(w_df) + 1))
                    db.save_watchlist_rankings(w_df.to_dict(orient="records"))
                    st.session_state["watchlist_results_cache"] = w_df
                    st.success("Watchlist re-analysis completed.")
                else:
                    st.warning("No watchlist stocks produced valid technical results.")

    watch_df = st.session_state.get("watchlist_results_cache")
    if watch_df is not None and not watch_df.empty:
        st.markdown("##### Watchlist Analysis Table")
        w_cols = [
            c for c in [
                "Rank", "Symbol", "Company", "score", "rating", "LTP",
                "Traded Value", "Volume", "RSI14", "MACD", "MACD Signal",
                "SMA20", "SMA50", "EMA20", "EMA50", "Volume Ratio",
                "Return 5D %", "Return 20D %", "Volatility 20D %", "Close", "Latest Date",
            ]
            if c in watch_df.columns
        ]
        st.dataframe(watch_df[w_cols], use_container_width=True, hide_index=True)
    else:
        st.info("No Watchlist analysis saved yet. Select stocks above and click Re-analyze Watchlist Stocks Only.")
else:
    st.info("No saved ranking yet. Click 'Run Full Universe Technical Analysis' to start.")


# ============================================================
# STOCK RESEARCH & CHARTS
# ============================================================
st.subheader("Stock Research & Charts")

explorer_options = selected_symbols
if ranking_df is not None and not ranking_df.empty and "Symbol" in ranking_df.columns:
    explorer_options = ranking_df["Symbol"].dropna().astype(str).tolist()

selected_symbol = ""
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
    profile = stock_helpers.extract_profile(details)
    company_name = profile.get("company_name", "") or ""

    if company_name:
        st.markdown(f"### {selected_symbol} — {company_name}")
    else:
        st.markdown(f"### {selected_symbol}")

    tab1, tab2, tab3, tab4 = st.tabs(
        ["Overview & Fundamentals", "Charts & Recent Indicators", "Shareholding", "News & Profile"]
    )

    with tab1:
        stock_helpers.render_fundamentals(details, pe_df, selected_symbol, history)

    with tab2:
        if history_error:
            st.warning(f"History error: {history_error}")
        if not history.empty:
            technical = calculate_technical_indicators(history)
            stock_helpers.render_candlestick(selected_symbol, technical)

            if not technical.empty:
                last = technical.iloc[-1]
                stock_label = f"{selected_symbol} — {company_name}" if company_name else selected_symbol
                recent = pd.DataFrame([
                    {
                        "Stock Name": stock_label,
                        "Symbol": selected_symbol,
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
                st.markdown("##### Recent Technical Indicators")
                st.dataframe(recent, use_container_width=True, hide_index=True)

            stock_helpers.render_price_table(history, last_n=90)
            stock_helpers.render_seasonality(history)
        else:
            st.info("No usable historical data returned.")

    with tab3:
        stock_helpers.render_shareholding(details)

    with tab4:
        stock_helpers.render_news_cards(news_df, selected_symbol)
        stock_helpers.render_profile(details)


# ============================================================
# SHAREHOLDING MOVEMENT SCANNER
# ============================================================
st.subheader("Shareholding Movement Scanner")
st.caption(
    "Scans company shareholding tables for changes between reported periods. "
    "Positive changes in director, government, institutional and foreign holdings "
    "are treated as positive; public holding change is displayed but not scored."
)

latest_scan_date = db.latest_ownership_scan_date()
saved_scan_rows = db.list_ownership_scans(latest_scan_date) if latest_scan_date else []

scan_btn = st.button("Scan DSE Universe for Ownership Changes", key="ownership_scan_button")

if scan_btn:
    if not selected_symbols:
        st.warning("No eligible symbols available.")
    else:
        with st.spinner("Scanning company shareholding tables..."):
            scan_rows = []
            progress = st.progress(0)
            status_text = st.empty()

            for i, symbol in enumerate(selected_symbols):
                status_text.write(f"Scanning ownership: {symbol} ({i + 1}/{len(selected_symbols)})")
                details, detail_error = load_company_details(symbol)
                if not detail_error and details is not None:
                    rec = ownership.scan_symbol_ownership(symbol, details)
                    if rec:
                        scan_rows.append(rec)
                progress.progress((i + 1) / max(len(selected_symbols), 1))

            progress.empty()
            status_text.empty()

            if scan_rows:
                scan_rows.sort(key=lambda x: x.get("_sort_score", 0), reverse=True)
                for idx, r in enumerate(scan_rows, start=1):
                    r["Rank"] = idx

                saved_n = db.save_ownership_scan(
                    now_dhaka().date().isoformat(), scan_rows
                )
                st.success(f"Saved {saved_n} ownership records.")
                st.rerun()
            else:
                st.warning(
                    "Provider returned no comparable multi-period shareholding tables "
                    "for the scanned symbols."
                )

if saved_scan_rows:
    st.caption(
        f"Showing latest saved scan: {latest_scan_date} ({len(saved_scan_rows)} companies)"
    )
    render_ownership_heatmap(saved_scan_rows)
    render_ownership_table(saved_scan_rows)
else:
    st.info(
        "No saved ownership scan found yet. Click 'Scan DSE Universe for Ownership Changes' above; "
        "after scanning, the table will remain visible on every page load."
    )


# ============================================================
# PRIVATE AI RESEARCH DESK (GROK / GROQ)
# ============================================================
st.divider()
st.subheader("Private AI Research Desk")
st.caption("Powered by DSE Investment Genius (Groq / Grok-style reasoning) · Educational research only")

api_key = _read_app_secret("GROQ_API_KEY")
assistant_password = _read_app_secret("AI_ASSISTANT_PASSWORD")
groq_model = _read_app_secret("GROQ_MODEL", "llama-3.3-70b-versatile")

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

        for message in st.session_state.ai_assistant_messages:
            with st.chat_message(message["role"]):
                st.markdown(message["content"])

        user_prompt = st.chat_input(
            "Ask anything about rankings, stocks, watchlist, ownership, risk, portfolio..."
        )

        if user_prompt:
            clean_prompt = user_prompt.strip()[:3500]
            st.session_state.ai_assistant_messages.append(
                {"role": "user", "content": clean_prompt}
            )
            with st.chat_message("user"):
                st.markdown(clean_prompt)

            ranking_df_ctx = (
                st.session_state.get("ranking_cache")
                if isinstance(st.session_state.get("ranking_cache"), pd.DataFrame)
                else pd.DataFrame()
            )

            market_summary = {}
            try:
                if isinstance(current_feed_prices, pd.DataFrame) and not current_feed_prices.empty:
                    trade_sum = stock_helpers.to_num(current_feed_prices["trade"]).sum() if "trade" in current_feed_prices.columns else None
                    vol_sum = stock_helpers.to_num(current_feed_prices["volume"]).sum() if "volume" in current_feed_prices.columns else None
                    val_sum = stock_helpers.to_num(current_feed_prices["value"]).sum() if "value" in current_feed_prices.columns else None
                    chg = stock_helpers.to_num(current_feed_prices["change"]) if "change" in current_feed_prices.columns else pd.Series(dtype=float)
                    market_summary = {
                        "total_trades": int(trade_sum) if pd.notna(trade_sum) else None,
                        "total_volume": float(vol_sum) if pd.notna(vol_sum) else None,
                        "total_value_million_bdt": round(float(val_sum), 2) if pd.notna(val_sum) else None,
                        "advanced": int((chg > 0).sum()),
                        "declined": int((chg < 0).sum()),
                        "unchanged": int((chg == 0).sum()),
                    }
            except Exception:
                pass

            ranking_top = []
            if not ranking_df_ctx.empty:
                cols = [
                    c for c in [
                        "Rank", "Symbol", "score", "rating", "Trend Signal",
                        "LTP", "Traded Value (Cr)", "rsi", "return_5d",
                        "return_20d", "close"
                    ] if c in ranking_df_ctx.columns
                ]
                ranking_top = (
                    ranking_df_ctx.head(30)[cols]
                    .round(2)
                    .replace({np.nan: None})
                    .to_dict(orient="records")
                )

            selected_info = {"symbol": selected_symbol}
            try:
                if selected_symbol and isinstance(selected_history, pd.DataFrame) and not selected_history.empty:
                    last = selected_history.iloc[-1]
                    selected_info.update({
                        "latest_close": float(last.get("close")) if pd.notna(last.get("close")) else None,
                        "rsi": float(last.get("RSI14"))
                        if "RSI14" in selected_history.columns and pd.notna(last.get("RSI14"))
                        else None,
                    })
            except Exception:
                pass

            portfolio_ctx = ""
            try:
                price_lookup = st.session_state.get("price_lookup", {})
                if price_lookup:
                    portfolio_ctx = build_portfolio_context(price_lookup)
            except Exception:
                portfolio_ctx = ""

            context = {
                "retrieved_at_dhaka": now_dhaka().isoformat(),
                "selected_symbol": selected_symbol,
                "market_summary": market_summary,
                "ranking_top_30": ranking_top,
                "selected_stock": selected_info,
                "latest_ownership_scan_date": latest_scan_date,
                "ownership_scanned_rows_count": len(saved_scan_rows),
            }

            system_prompt = f"""
You are DSE Investment Genius — a private institutional-grade equity research analyst specializing in the Dhaka Stock Exchange (DSE), Bangladesh.

Strict rules:
1. Use ONLY the data provided in CONTEXT. If missing, say "Data not available".
2. Priority order: Liquidity (Traded Value) -> Ownership quality -> Technical strength -> Sector -> Valuation.
3. Confirmed foreign + institutional buying is a positive signal; be skeptical of pure retail momentum.
4. Every stock idea must include: Action (Buy / Hold / Watch / Avoid), Confidence (Low/Medium/High), Time horizon, Key reasons, Key risks.
5. Educational research only, not buy/sell instructions.

CONTEXT:
{json.dumps(context, indent=2, default=str)}

{portfolio_ctx}
"""

            chat_messages = [{"role": "system", "content": system_prompt}]
            chat_messages += st.session_state.ai_assistant_messages[-12:]

            try:
                from groq import Groq

                client = Groq(api_key=api_key)
                candidate_models = [
                    groq_model,
                    "llama-3.3-70b-versatile",
                    "llama3-70b-8192",
                    "mixtral-8x7b-32768",
                ]
                # Deduplicate while preserving order
                seen = set()
                models_to_try = [m for m in candidate_models if m and not (m in seen or seen.add(m))]

                answer = None
                last_exc = None
                with st.chat_message("assistant"):
                    with st.spinner("DSE Investment Genius is analysing..."):
                        for model_id in models_to_try:
                            try:
                                completion = client.chat.completions.create(
                                    model=model_id,
                                    messages=chat_messages,
                                    temperature=0.25,
                                    max_tokens=1800,
                                )
                                answer = completion.choices[0].message.content or "Empty response."
                                break
                            except Exception as m_exc:
                                last_exc = m_exc
                                continue

                    if answer:
                        st.markdown(answer)
                    else:
                        st.error(f"Groq AI request failed: {last_exc}")

                if answer:
                    st.session_state.ai_assistant_messages.append(
                        {"role": "assistant", "content": answer}
                    )
            except Exception as exc:
                st.error(f"AI request failed: {exc}")
