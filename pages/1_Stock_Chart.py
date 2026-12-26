import streamlit as st
import pandas as pd
import numpy as np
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

st.set_page_config(page_title="Stock Research & Fundamentals", layout="wide")

st.markdown("""
<style>
.stApp { background: #000000 !important; color: #f3f4f6 !important; }
[data-testid="stHeader"] { background: #000000 !important; border-bottom: 1px solid #1f1f1f; }
[data-testid="stSidebar"] { background: #050505 !important; border-right: 1px solid #1f1f1f; }
section[data-testid="stSidebar"] * { color: #e5e7eb !important; }
[data-testid="stMetric"] {
    background: #0a0a0a !important;
    border: 1px solid #1f1f1f !important;
    border-radius: 12px !important;
    padding: 0.8rem 0.95rem !important;
}
[data-testid="stMetricLabel"] { color: #9ca3af !important; }
[data-testid="stMetricValue"] { color: #ffffff !important; }
[data-testid="stDataFrame"] { background: #0a0a0a !important; border: 1px solid #1f1f1f !important; }
[data-testid="stExpander"] { background: #0a0a0a !important; border: 1px solid #1f1f1f !important; }
h1, h2, h3, h4 { color: #ffffff !important; }
</style>
""", unsafe_allow_html=True)

st.title("📊 Stock Research & Fundamentals")
st.caption("Chart, technical indicators, profile, fundamentals, shareholding, price table, seasonality and news — all in one place.")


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
        for c in ["open", "high", "low", "close", "volume", "ltp", "value", "trade"]:
            if c in df.columns:
                df[c] = pd.to_numeric(df[c], errors="coerce")
        if "close" not in df.columns and "ltp" in df.columns:
            df["close"] = df["ltp"]
        if "close" not in df.columns:
            return pd.DataFrame()
        df = df.dropna(subset=["date", "close"]).sort_values("date").reset_index(drop=True)

        # Basic indicators
        close = df["close"].astype(float)
        df["SMA20"] = close.rolling(20, min_periods=10).mean()
        df["SMA50"] = close.rolling(50, min_periods=20).mean()
        df["EMA20"] = close.ewm(span=20, adjust=False).mean()
        df["EMA50"] = close.ewm(span=50, adjust=False).mean()
        df["EMA200"] = close.ewm(span=200, adjust=False, min_periods=20).mean()

        delta = close.diff()
        gain = delta.clip(lower=0).rolling(14).mean()
        loss = -delta.clip(upper=0).rolling(14).mean()
        rs = gain / loss.replace(0, np.nan)
        df["RSI14"] = 100 - (100 / (1 + rs))

        ema12 = close.ewm(span=12, adjust=False).mean()
        ema26 = close.ewm(span=26, adjust=False).mean()
        df["MACD"] = ema12 - ema26
        df["MACD_Signal"] = df["MACD"].ewm(span=9, adjust=False).mean()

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
    st.error("Could not load DSE symbols from BDShare.")
    st.stop()

symbol = st.selectbox("Select DSE trading symbol", symbols, index=0)

today = date.today()
start = today - timedelta(days=550)

with st.spinner(f"Loading research data for {symbol}..."):
    hist = load_history(symbol, start.isoformat(), today.isoformat())
    details = load_details(symbol)
    pe_norm = load_pe()
    news_df = load_news()

if not hist.empty:
    last = hist.iloc[-1]
    prev_close = hist["close"].iloc[-2] if len(hist) > 1 else last["close"]
    chg = last["close"] - prev_close
    chg_pct = (chg / prev_close * 100) if prev_close else 0

    vol_avg = hist["volume"].rolling(20, min_periods=5).mean().iloc[-1] if "volume" in hist.columns else np.nan
    last_vol = last.get("volume", np.nan)
    vol_ratio = (last_vol / vol_avg) if (pd.notna(vol_avg) and vol_avg > 0 and pd.notna(last_vol)) else np.nan

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Last Close", f"{last['close']:.2f}", f"{chg:+.2f} ({chg_pct:+.2f}%)")
    c2.metric("RSI (14)", f"{last['RSI14']:.1f}" if pd.notna(last.get("RSI14")) else "—")
    c3.metric("Volume vs 20D Avg", f"{vol_ratio:.1f}x" if pd.notna(vol_ratio) else "—")
    c4.metric("Trading Days", f"{len(hist)}")

    # --- Multi-panel StockNow-style chart ---
    stock_helpers.render_candlestick(symbol, hist)

    # --- Tabs for Fundamentals, Shareholding, Price Table, Seasonality ---
    tab1, tab2, tab3, tab4 = st.tabs(
        ["Fundamentals & Profile", "Shareholding", "Price Table & Seasonality", "News & Events"]
    )

    with tab1:
        if details is not None:
            stock_helpers.render_fundamentals(
                details,
                pe_norm if not pe_norm.empty else None,
                symbol,
                hist,
            )
        else:
            st.info("Company details unavailable.")

    with tab2:
        if details is not None:
            stock_helpers.render_shareholding(details)
        else:
            st.info("Shareholding data unavailable.")

    with tab3:
        stock_helpers.render_price_table(hist, 90)
        st.divider()
        stock_helpers.render_seasonality(hist)

    with tab4:
        if not news_df.empty:
            # Filter by symbol if column exists
            ncols = [str(c).lower() for c in news_df.columns]
            if any("symbol" in c for c in ncols):
                sym_col = next(c for c in news_df.columns if "symbol" in str(c).lower())
                filtered = news_df[news_df[sym_col].astype(str).str.upper().str.contains(symbol, na=False)]
                if not filtered.empty:
                    news_df = filtered
        stock_helpers.render_news_cards(news_df, symbol)

else:
    st.warning(f"No historical data found for {symbol}.")
