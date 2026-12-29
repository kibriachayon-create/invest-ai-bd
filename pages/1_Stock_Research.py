import streamlit as st
import pandas as pd
import numpy as np
import json
from datetime import date, timedelta

import db
import stock_helpers
from bdshare import (
    get_current_trade_data,
    get_last_trade_price_data,
    get_historical_data,
    get_company_details,
    get_latest_pe,
    get_news,
)

db.init_db()

st.set_page_config(page_title="Stock Chart, Fundamentals & News", layout="wide")

from ui_theme import render_shell
render_shell("Stock Research")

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

st.title("📊 Stock Chart, Fundamentals & News")
st.caption("All-in-one StockNow-style page: multi-panel chart, indicators, fundamentals, company profile, shareholding, price table, seasonality, AI advice and news.")


def _secret_value(name, default=""):
    try:
        val = st.secrets.get(name, default)
        return str(val).strip() if val is not None else default
    except Exception:
        return default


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


def compute_technical_score(df):
    """Composite 0-100 score based on RSI, MACD, SMA/EMA and Volume ratio."""
    if df is None or df.empty or "close" not in df.columns:
        return None
    row = df.iloc[-1]
    close = row.get("close", np.nan)
    if pd.isna(close) or close <= 0:
        return None

    comps = {}
    rsi = row.get("RSI14", np.nan)
    if pd.notna(rsi):
        comps["rsi"] = 15 if 45 <= rsi <= 65 else (10 if 35 <= rsi < 45 or 65 < rsi <= 75 else (4 if rsi < 35 else 2))

    macd, sig = row.get("MACD", np.nan), row.get("MACD_Signal", np.nan)
    if pd.notna(macd) and pd.notna(sig):
        comps["macd"] = 20 if macd > sig and macd > 0 else (14 if macd > sig else (6 if macd < sig and macd > 0 else 0))

    for col, wt in [("SMA20", 15), ("SMA50", 15)]:
        v = row.get(col, np.nan)
        if pd.notna(v):
            comps[col] = wt if close > v else 3

    e20, e50 = row.get("EMA20", np.nan), row.get("EMA50", np.nan)
    if pd.notna(e20) and pd.notna(e50):
        comps["ema"] = 15 if close > e20 and e20 > e50 else (8 if close > e20 else 2)

    vol_sma = df["volume"].rolling(20, min_periods=10).mean().iloc[-1] if "volume" in df.columns else np.nan
    last_vol = row.get("volume", np.nan)
    if pd.notna(vol_sma) and vol_sma > 0 and pd.notna(last_vol):
        ratio = last_vol / vol_sma
        comps["vol"] = 10 if ratio >= 1.5 else (7 if ratio >= 1 else 3)

    if not comps:
        return None
    max_w = {"rsi": 15, "macd": 20, "SMA20": 15, "SMA50": 15, "ema": 15, "vol": 10}
    available = sum(max_w[k] for k in comps)
    score = round(sum(comps.values()) / available * 100, 1)
    rating = (
        "Strong Bullish" if score >= 80
        else "Bullish" if score >= 65
        else "Neutral" if score >= 50
        else "Bearish" if score >= 35
        else "Strong Bearish"
    )
    return score, rating


# ---------------- Load Data ----------------

symbols = load_symbols()
if not symbols:
    st.error("Could not load DSE symbols from BDShare.")
    st.stop()

top_col1, top_col2 = st.columns([4, 1])
with top_col1:
    symbol = st.selectbox("Select DSE trading symbol", symbols, index=0)
with top_col2:
    st.write("")
    st.write("")
    if st.button("＋ Add to Watchlist", use_container_width=True):
        try:
            db.add_watch(symbol, None, "Added from Stock Research")
            st.success(f"{symbol} added to persistent watchlist.")
        except Exception as exc:
            st.warning(f"Could not add to watchlist: {exc}")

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

    score_res = compute_technical_score(hist)

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Last Close", f"{last['close']:.2f}", f"{chg:+.2f} ({chg_pct:+.2f}%)")
    c2.metric("RSI (14)", f"{last['RSI14']:.1f}" if pd.notna(last.get("RSI14")) else "—")
    c3.metric("Volume vs 20D Avg", f"{vol_ratio:.1f}x" if pd.notna(vol_ratio) else "—")
    c4.metric("Trading Days", f"{len(hist)}")
    c5.metric("Technical Score", f"{score_res[0]}/100" if score_res else "—", score_res[1] if score_res else None)

    # 1) Chart with error boundary
    try:
        stock_helpers.render_candlestick(symbol, hist)
    except Exception as exc:
        st.warning(f"Chart rendering issue: {exc}")
    st.divider()

    # 2) Persistent AI-Wise Advice
    st.markdown("#### AI-Wise Advice")
    st.caption("Saved with date & time in database. Updates only when you click 'Generate Fresh AI Advice'.")
    latest_advice = None
    try:
        latest_advice = db.get_latest_ai_advice(symbol)
    except Exception:
        latest_advice = None

    if latest_advice:
        st.success(
            f"Last saved AI advice for {symbol}: "
            f"{latest_advice.get('run_at')} · Model: {latest_advice.get('model')} · "
            f"Action: {latest_advice.get('action')} · Confidence: {latest_advice.get('confidence')}"
        )
        st.markdown(latest_advice.get("advice_text") or "")
    else:
        st.info(f"No saved AI advice for {symbol} yet. Click 'Generate Fresh AI Advice'.")

    if st.button("Generate Fresh AI Advice", type="primary", key="research_fresh_ai_advice"):
        groq_key = _secret_value("GROQ_COMPARE_API_KEY") or _secret_value("GROQ_API_KEY")
        gemini_key = _secret_value("GEMINI_API_KEY")
        model_used, advice_text = "", ""
        context = {
            "symbol": symbol,
            "latest_close": float(last["close"]),
            "technical_score": {"score": score_res[0], "rating": score_res[1]} if score_res else None,
            "rsi": float(last["RSI14"]) if pd.notna(last.get("RSI14")) else None,
            "macd": float(last["MACD"]) if pd.notna(last.get("MACD")) else None,
            "vol_ratio": float(vol_ratio) if pd.notna(vol_ratio) else None,
        }
        prompt = (
            f"Give a concise institutional equity research advice for DSE stock {symbol} "
            f"using only the supplied context: {json.dumps(context, default=str)}. "
            "Include: Action (Buy/Hold/Avoid/Watch), Confidence (Low/Medium/High), 3 key data-driven reasons, "
            "key risks, and disclaimer that this is educational research, not personalized financial advice."
        )
        try:
            if groq_key:
                model_used = _secret_value("GROQ_COMPARE_MODEL", "openai/gpt-oss-120b")
                advice_text = stock_helpers.call_provider("Groq", groq_key, model_used, prompt, timeout=60)
            elif gemini_key:
                model_used = _secret_value("GEMINI_MODEL", "gemini-3.5-flash-lite")
                advice_text = stock_helpers.call_provider("Gemini", gemini_key, model_used, prompt, timeout=60)
            else:
                st.error("No Groq or Gemini API key configured in Secrets.")
        except Exception as exc:
            st.error(f"AI advice failed: {exc}")

        if advice_text:
            run_at_str = pd.Timestamp.now(tz="Asia/Dhaka").strftime("%Y-%m-%d %H:%M:%S")
            low_txt = advice_text.lower()
            action = "Buy / Accumulate" if ("buy" in low_txt or "accumulate" in low_txt) else (
                "Avoid / Sell" if ("avoid" in low_txt or "sell" in low_txt) else ("Hold" if "hold" in low_txt else "Watch")
            )
            confidence = "High" if "high" in low_txt else ("Low" if "low" in low_txt else "Medium")
            try:
                db.save_ai_advice(
                    run_at=run_at_str,
                    symbol=symbol,
                    model=model_used,
                    action=action,
                    confidence=confidence,
                    score=score_res[0] if score_res else None,
                    advice_text=advice_text,
                    raw_json=json.dumps(context, default=str),
                )
                st.success(f"Fresh AI advice saved for {symbol} at {run_at_str}.")
                st.rerun()
            except Exception as exc:
                st.warning(f"Could not save advice: {exc}")

    st.divider()

    # 3) Fundamentals + Profile + Shareholding
    if details is not None:
        try:
            stock_helpers.render_fundamentals(
                details,
                pe_norm if not pe_norm.empty else None,
                symbol,
                hist,
            )
        except Exception as exc:
            st.warning(f"Fundamentals rendering issue: {exc}")
        st.divider()

        try:
            stock_helpers.render_shareholding(details)
        except Exception as exc:
            st.warning(f"Shareholding rendering issue: {exc}")
        st.divider()
    else:
        st.info("Company details unavailable.")

    # 4) Price Table + CSV download + Seasonality
    try:
        stock_helpers.render_price_table(hist, 90)
        st.download_button(
            "⬇️ Download price history CSV",
            hist.to_csv(index=False).encode("utf-8-sig"),
            file_name=f"{symbol}_price_history_{today.isoformat()}.csv",
            mime="text/csv",
        )
    except Exception as exc:
        st.warning(f"Price table issue: {exc}")
    st.divider()

    try:
        stock_helpers.render_seasonality(hist)
    except Exception as exc:
        st.warning(f"Seasonality chart issue: {exc}")
    st.divider()

    # 5) News & Announcements
    st.subheader(f"📰 News & Announcements for {symbol}")
    try:
        if not news_df.empty:
            ncols = [str(c).lower() for c in news_df.columns]
            if any("symbol" in c for c in ncols):
                sym_col = next(c for c in news_df.columns if "symbol" in str(c).lower())
                filtered = news_df[news_df[sym_col].astype(str).str.upper().str.contains(symbol, na=False)]
                if not filtered.empty:
                    news_df = filtered
        stock_helpers.render_news_cards(news_df, symbol)
    except Exception as exc:
        st.warning(f"News rendering issue: {exc}")

else:
    st.warning(f"No historical data found for {symbol}.")
