import streamlit as st
import pandas as pd
from datetime import date, timedelta
import stock_helpers
from bdshare import get_current_trade_data, get_last_trade_price_data, get_historical_data

st.set_page_config(page_title="Stock Chart and Indicators", layout="wide")
st.title("📊 Stock Chart and Indicators")

st.markdown("""
<style>
.stApp { background: #000000 !important; color: #f3f4f6 !important; }
[data-testid="stHeader"] { background: #000000 !important; }
[data-testid="stSidebar"] { background: #050505 !important; }
section[data-testid="stSidebar"] * { color: #e5e7eb !important; }
</style>
""", unsafe_allow_html=True)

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
        for c in ["open", "high", "low", "close", "volume", "ltp"]:
            if c in df.columns:
                df[c] = pd.to_numeric(df[c], errors="coerce")
        if "close" not in df.columns and "ltp" in df.columns:
            df["close"] = df["ltp"]
        if "close" not in df.columns:
            return pd.DataFrame()
        return df.dropna(subset=["date", "close"]).sort_values("date").reset_index(drop=True)
    except Exception:
        return pd.DataFrame()

symbols = load_symbols()
if not symbols:
    st.error("Could not load DSE symbols.")
    st.stop()

symbol = st.selectbox("Company", symbols, index=0)
today = date.today()
start = today - timedelta(days=550)
hist = load_history(symbol, start.isoformat(), today.isoformat())

if not hist.empty:
    close = hist["close"].astype(float)
    hist["RSI14"] = 100 - (100 / (1 + close.diff().clip(lower=0).rolling(14).mean() / (-close.diff().clip(upper=0).rolling(14).mean()).replace(0, float("nan"))))
    vol_avg = hist["volume"].rolling(20, min_periods=5).mean().iloc[-1] if "volume" in hist.columns else float("nan")
    last_vol = hist["volume"].iloc[-1] if "volume" in hist.columns else float("nan")
    vol_ratio = last_vol / vol_avg if vol_avg and vol_avg > 0 else float("nan")

    c1, c2, c3 = st.columns(3)
    c1.metric("Last close in history", f"{hist['close'].iloc[-1]:.2f}")
    c2.metric("RSI (14)", f"{hist['RSI14'].iloc[-1]:.1f}")
    c3.metric("Volume vs 20-day average", f"{vol_ratio:.1f}x" if pd.notna(vol_ratio) else "—")
    st.caption(f"{len(hist)} trading days · Prices are not adjusted for bonus or rights shares.")
    stock_helpers.render_candlestick(symbol, hist)
