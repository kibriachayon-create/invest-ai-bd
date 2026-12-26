import streamlit as st
import pandas as pd
from datetime import date, timedelta

import stock_helpers
from bdshare import (
    get_current_trade_data,
    get_last_trade_price_data,
    get_historical_data,
    get_company_details,
    get_latest_pe,
    get_news,
)

st.set_page_config(page_title="Fundamentals & News", layout="wide")
st.title("📊 Fundamentals, Company Info & News")
st.caption("StockNow-style view: profile, fundamentals, shareholding, price table, seasonality, and news cards.")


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
    return sorted([s for s in pd.concat(frames).dropna().unique().tolist() if s and s != "NAN"])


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


@st.cache_data(ttl=600, show_spinner=False)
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
        for c in ["open", "high", "low", "close", "volume", "ltp", "value", "trade"]:
            if c in df.columns:
                df[c] = pd.to_numeric(df[c], errors="coerce")
        if "close" not in df.columns and "ltp" in df.columns:
            df["close"] = df["ltp"]
        return df.dropna(subset=["date", "close"]).sort_values("date").reset_index(drop=True)
    except Exception:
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
    st.error("Could not load DSE symbols.")
    st.stop()

symbol = st.selectbox("Select DSE symbol", symbols, index=0)

if symbol:
    today = date.today()
    start = today - timedelta(days=550)
    with st.spinner(f"Loading fundamentals for {symbol}..."):
        details = load_details(symbol)
        pe_norm = load_pe()
        hist = load_history(symbol, start.isoformat(), today.isoformat())
        news_df = load_news()

    if details is not None:
        stock_helpers.render_fundamentals(details, pe_norm, symbol, hist)
        st.divider()
        stock_helpers.render_shareholding(details)
        st.divider()

    if not hist.empty:
        stock_helpers.render_price_table(hist, 90)
        st.divider()
        stock_helpers.render_seasonality(hist)
        st.divider()

    st.subheader(f"📰 News for {symbol}")
    if not news_df.empty:
        # filter if symbol col exists
        cols = [str(c).lower() for c in news_df.columns]
        if any("symbol" in c for c in cols):
            sym_col = next(c for c in news_df.columns if "symbol" in str(c).lower())
            filtered = news_df[news_df[sym_col].astype(str).str.upper().str.contains(symbol, na=False)]
            if not filtered.empty:
                news_df = filtered
    stock_helpers.render_news_cards(news_df, symbol)
