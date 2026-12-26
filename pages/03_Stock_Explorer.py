import streamlit as st
import pandas as pd
from datetime import date, timedelta
import plotly.express as px
import plotly.graph_objects as go

import stock_helpers
from bdshare import (
    get_current_trade_data,
    get_last_trade_price_data,
    get_historical_data,
    get_company_details,
    get_latest_pe,
    get_news,
)

st.set_page_config(page_title="Stock Explorer", layout="wide")
st.title("🔍 Stock Explorer")
st.caption("StockNow-style fundamentals, shareholding, candlestick chart, price table and seasonality.")


@st.cache_data(ttl=120, show_spinner=False)
def load_symbols():
    frames = []
    for fn in (get_current_trade_data, get_last_trade_price_data):
        try:
            df = fn()
            if isinstance(df, pd.DataFrame) and not df.empty:
                df = df.copy()
                df.columns = [str(c).strip().lower().replace(" ", "_") for c in df.columns]
                sym_col = next((c for c in df.columns if "symbol" in c or "code" in c), None)
                if sym_col:
                    frames.append(df[sym_col].astype(str).str.upper().str.strip())
        except Exception:
            pass
    if not frames:
        return []
    all_syms = pd.concat(frames).dropna().unique().tolist()
    return sorted([s for s in all_syms if s and s != "NAN"])


@st.cache_data(ttl=300, show_spinner=False)
def load_history(symbol, start_str, end_str):
    try:
        raw = get_historical_data(start_str, end_str, symbol)
        if not isinstance(raw, pd.DataFrame) or raw.empty:
            return pd.DataFrame()
        df = raw.copy()
        if isinstance(df.index, pd.DatetimeIndex) or str(df.index.name).lower() in ("date", "datetime"):
            df = df.reset_index()
        df.columns = [str(c).strip().lower().replace(" ", "_") for c in df.columns]
        date_col = next((c for c in df.columns if "date" in c), None)
        if not date_col:
            return pd.DataFrame()
        df = df.rename(columns={date_col: "date"})
        df["date"] = pd.to_datetime(df["date"], errors="coerce", dayfirst=True)
        for c in ["open", "high", "low", "close", "volume", "ltp"]:
            if c in df.columns:
                df[c] = pd.to_numeric(df[c], errors="coerce")
        if "close" not in df.columns and "ltp" in df.columns:
            df["close"] = df["ltp"]
        if "close" not in df.columns:
            return pd.DataFrame()
        df = df.dropna(subset=["date", "close"]).sort_values("date").reset_index(drop=True)
        # indicators
        close = df["close"]
        df["SMA20"] = close.rolling(20, min_periods=10).mean()
        df["SMA50"] = close.rolling(50, min_periods=20).mean()
        return df
    except Exception:
        return pd.DataFrame()


@st.cache_data(ttl=600, show_spinner=False)
def load_details(symbol):
    try:
        return get_company_details(symbol)
    except Exception:
        return None


@st.cache_data(ttl=600, show_spinner=False)
def load_pe():
    try:
        df = get_latest_pe()
        if isinstance(df, pd.DataFrame) and not df.empty:
            df = df.copy()
            df.columns = [str(c).strip().lower().replace(" ", "_").replace(".", "") for c in df.columns]
            return df
    except Exception:
        pass
    return pd.DataFrame()


@st.cache_data(ttl=300, show_spinner=False)
def load_news():
    try:
        df = get_news()
        if isinstance(df, pd.DataFrame):
            return df
    except Exception:
        pass
    return pd.DataFrame()


symbols = load_symbols()
if not symbols:
    st.error("Could not load DSE symbol list from BDShare.")
    st.stop()

symbol = st.selectbox("Select DSE symbol", symbols, index=0)

if symbol:
    today = date.today()
    start = today - timedelta(days=550)
    with st.spinner(f"Loading {symbol} data..."):
        hist = load_history(symbol, start.isoformat(), today.isoformat())
        details = load_details(symbol)
        pe_norm = load_pe()
        news_df = load_news()

    if not hist.empty:
        last = hist.iloc[-1]
        prev_close = hist["close"].iloc[-2] if len(hist) > 1 else last["close"]
        chg = last["close"] - prev_close
        chg_pct = (chg / prev_close * 100) if prev_close else 0

        c1, c2, c3, c4 = st.columns(4)
        c1.metric(f"{symbol} LTP", f"{last['close']:.2f}", f"{chg:+.2f} ({chg_pct:+.2f}%)")
        c2.metric("RSI (14)", f"{last['RSI14']:.2f}" if "RSI14" in hist.columns and pd.notna(last.get("RSI14")) else "—")
        c3.metric("SMA20", f"{last['SMA20']:.2f}" if pd.notna(last.get("SMA20")) else "—")
        c4.metric("SMA50", f"{last['SMA50']:.2f}" if pd.notna(last.get("SMA50")) else "—")

        stock_helpers.render_candlestick(symbol, hist)

        if details is not None:
            stock_helpers.render_fundamentals(details, pe_norm, symbol, hist)
            stock_helpers.render_shareholding(details)

        stock_helpers.render_price_table(hist, 90)
        stock_helpers.render_seasonality(hist)

        with st.expander("Recent News & Announcements", expanded=False):
            stock_helpers.render_news_cards(news_df, symbol)
    else:
        st.warning(f"No historical data found for {symbol}.")
