"""INVEST-AI BD | Market Intelligence — chart-first DSE research page."""
from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from common import DHAKA, add_indicators, bd_functions, get_history, get_market_snapshot

st.set_page_config(page_title="Market Intelligence | INVEST-AI BD", page_icon="📊", layout="wide")
st.title("📊 DSE Market Intelligence")
st.caption("A unified, chart-first market workspace inspired by the strongest ideas from StockChartBD, AmarStock and StockNow.")

# Data source and freshness are always visible. Feed retrieval time is not represented as exchange trade time.
prices, market_status, market_info, feed_error = get_market_snapshot()
if feed_error:
    st.error(f"Market data unavailable: {feed_error}")
if prices is None or prices.empty:
    st.warning("No market price feed is currently available. Refresh after the provider recovers.")
    st.stop()

prices = prices.copy()
prices["symbol"] = prices["symbol"].astype(str).str.upper().str.strip()
prices["ltp"] = pd.to_numeric(prices.get("ltp"), errors="coerce")
prices = prices[prices["symbol"].ne("")].drop_duplicates("symbol", keep="last")
priced = prices[prices["ltp"].gt(0)].copy()
if priced.empty:
    st.warning("The provider returned symbols but no valid positive prices.")
    st.stop()

def numeric_col(frame: pd.DataFrame, name: str) -> pd.Series:
    if name not in frame:
        return pd.Series(np.nan, index=frame.index, dtype=float)
    return pd.to_numeric(frame[name], errors="coerce")

def fmt_bdt(value):
    return "—" if pd.isna(value) else f"৳{value:,.2f}"

def pct_change(row):
    change = row.get("change")
    if pd.notna(change):
        return float(change)
    ycp = row.get("ycp")
    ltp = row.get("ltp")
    return (ltp / ycp - 1) * 100 if pd.notna(ycp) and ycp else np.nan

priced["change_pct"] = priced.apply(pct_change, axis=1)
priced["value"] = numeric_col(priced, "value")
priced["volume"] = numeric_col(priced, "volume")
gainers = priced[priced["change_pct"].gt(0)].sort_values("change_pct", ascending=False)
losers = priced[priced["change_pct"].lt(0)].sort_values("change_pct")
turnover = priced.sort_values("value", ascending=False, na_position="last")

with st.sidebar:
    st.subheader("Market workspace")
    st.caption(f"Provider status: {market_status}")
    st.caption(f"Symbols returned: {len(prices):,} · Valid prices: {len(priced):,}")
    if st.button("↻ Refresh market data", use_container_width=True):
        st.cache_data.clear()
        st.rerun()
    st.divider()
    symbols = sorted(priced["symbol"].unique().tolist())
    selected_symbol = st.selectbox("Select a DSE instrument", symbols, index=0)
    history_days = st.selectbox("Chart history", [90, 180, 365, 550, 1000], index=3, format_func=lambda x: f"{x} calendar days")
    show_sma = st.checkbox("Show SMA 20 / 50", value=True)
    show_ema = st.checkbox("Show EMA 20", value=False)
    show_bollinger = st.checkbox("Show Bollinger bands", value=False)

m1, m2, m3, m4 = st.columns(4)
m1.metric("Instruments with prices", f"{len(priced):,}")
m2.metric("Advancers", f"{len(gainers):,}")
m3.metric("Decliners", f"{len(losers):,}")
total_value = priced["value"].sum(min_count=1)
m4.metric("Reported traded value", "—" if pd.isna(total_value) else f"{total_value:,.2f}", help="Displayed in the provider's native unit; not converted until verified.")

tab_market, tab_chart, tab_scan, tab_data = st.tabs(["🌐 Market overview", "📈 Stock chart & analysis", "🔎 Market screener", "📋 Full market table"])

with tab_market:
    st.subheader("Market breadth")
    left, right = st.columns(2)
    with left:
        st.markdown("**Top gainers**")
        cols = [c for c in ["symbol", "ltp", "change_pct", "volume"] if c in gainers]
        st.dataframe(gainers[cols].head(10).rename(columns={"symbol":"Symbol","ltp":"LTP (৳)","change_pct":"Change %","volume":"Volume"}), use_container_width=True, hide_index=True)
    with right:
        st.markdown("**Top decliners**")
        cols = [c for c in ["symbol", "ltp", "change_pct", "volume"] if c in losers]
        st.dataframe(losers[cols].head(10).rename(columns={"symbol":"Symbol","ltp":"LTP (৳)","change_pct":"Change %","volume":"Volume"}), use_container_width=True, hide_index=True)
    st.markdown("**Most active by reported traded value**")
    cols = [c for c in ["symbol", "ltp", "change_pct", "volume", "value", "trade"] if c in turnover]
    st.dataframe(turnover[cols].head(15).rename(columns={"symbol":"Symbol","ltp":"LTP (৳)","change_pct":"Change %","volume":"Volume","value":"Value (provider unit)","trade":"Trades"}), use_container_width=True, hide_index=True)
    st.caption("Market status and provider retrieval are shown for context. The feed retrieval time is not proof of the exchange's last trade timestamp.")

with tab_chart:
    st.subheader(f"{selected_symbol} — price and technical dashboard")
    selected_row = priced[priced["symbol"].eq(selected_symbol)].iloc[-1]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Last available price", fmt_bdt(selected_row.get("ltp")))
    c2.metric("Daily change", "—" if pd.isna(selected_row.get("change_pct")) else f"{selected_row.get('change_pct'):+.2f}%")
    c3.metric("Volume", "—" if pd.isna(selected_row.get("volume")) else f"{selected_row.get('volume'):,.0f}")
    c4.metric("Price source", str(selected_row.get("price_source", "Provider feed")))

    with st.spinner(f"Loading {selected_symbol} historical prices…"):
        history, history_error = get_history(selected_symbol, int(history_days))
    if history_error:
        st.warning(f"Historical data issue: {history_error}")
    if history is None or history.empty:
        st.info("No historical price series is available for this instrument.")
    else:
        hist = add_indicators(history.copy())
        if "date" not in hist:
            hist = hist.reset_index()
        hist["date"] = pd.to_datetime(hist["date"], errors="coerce")
        hist = hist.dropna(subset=["date", "close"]).sort_values("date")
        fig = go.Figure()
        if all(c in hist for c in ["open", "high", "low", "close"]):
            fig.add_trace(go.Candlestick(x=hist["date"], open=hist["open"], high=hist["high"], low=hist["low"], close=hist["close"], name="Price"))
        else:
            fig.add_trace(go.Scatter(x=hist["date"], y=hist["close"], mode="lines", name="Close"))
        if show_sma:
            for col, label in [("sma_20","SMA 20"),("sma_50","SMA 50")]:
                if col in hist:
                    fig.add_trace(go.Scatter(x=hist["date"], y=hist[col], mode="lines", name=label))
        if show_ema and "ema_20" in hist:
            fig.add_trace(go.Scatter(x=hist["date"], y=hist["ema_20"], mode="lines", name="EMA 20"))
        if show_bollinger:
            close = pd.to_numeric(hist["close"], errors="coerce")
            mid = close.rolling(20).mean()
            sd = close.rolling(20).std()
            fig.add_trace(go.Scatter(x=hist["date"], y=mid + 2*sd, name="BB upper", line=dict(dash="dot")))
            fig.add_trace(go.Scatter(x=hist["date"], y=mid - 2*sd, name="BB lower", line=dict(dash="dot")))
        fig.update_layout(height=520, template="plotly_dark", xaxis_rangeslider_visible=False, margin=dict(l=10,r=10,t=30,b=10), legend=dict(orientation="h"))
        st.plotly_chart(fig, use_container_width=True)
        if "volume" in hist:
            vol_fig = go.Figure(go.Bar(x=hist["date"], y=hist["volume"], name="Volume"))
            vol_fig.update_layout(height=180, template="plotly_dark", margin=dict(l=10,r=10,t=20,b=10), showlegend=False)
            st.plotly_chart(vol_fig, use_container_width=True)
        latest = hist.iloc[-1]
        technical_cols = [("RSI 14", "rsi"), ("MACD", "macd"), ("MACD signal", "macd_signal"), ("SMA 20", "sma_20"), ("SMA 50", "sma_50"), ("EMA 20", "ema_20")]
        metric_cols = st.columns(3)
        for i, (label, col) in enumerate(technical_cols):
            val = latest.get(col, np.nan)
            metric_cols[i % 3].metric(label, "—" if pd.isna(val) else f"{val:.2f}")
        st.caption(f"Historical observations: {len(hist):,} · Latest history date: {hist['date'].iloc[-1].date()} · Indicators are calculated from available closing prices.")
        with st.expander("View historical data"):
            st.dataframe(hist.tail(100).sort_values("date", ascending=False), use_container_width=True, hide_index=True)

with tab_scan:
    st.subheader("Quick technical screener")
    st.caption("A transparent first-pass screen using available historical closes. It is not a validated buy signal.")
    min_history = st.slider("Minimum historical observations", 20, 100, 55, 5)
    signal_filter = st.selectbox("Signal filter", ["All", "Above SMA 20", "Above SMA 20 and SMA 50", "RSI below 35", "RSI 45–65", "MACD above signal"])
    scan_limit = st.selectbox("Universe", [25, 50, 100, 200, "All priced instruments"], index=2)
    scan_symbols = symbols if scan_limit == "All priced instruments" else symbols[:int(scan_limit)]
    if st.button("Run technical screen", type="primary", use_container_width=True):
        rows, failures = [], []
        progress = st.progress(0)
        status = st.empty()
        for i, sym in enumerate(scan_symbols):
            h, err = get_history(sym, 550)
            if h is None or h.empty:
                failures.append({"Symbol": sym, "Reason": err or "No history"})
            else:
                x = add_indicators(h)
                last = x.iloc[-1]
                row = {"Symbol":sym,"Price":last.get("close"),"History rows":len(x),"RSI":last.get("rsi"),"MACD":last.get("macd"),"MACD signal":last.get("macd_signal"),"SMA 20":last.get("sma_20"),"SMA 50":last.get("sma_50"),"Volume":last.get("volume"),"History date":last.get("date")}
                if len(x) < min_history:
                    failures.append({"Symbol":sym,"Reason":f"Only {len(x)} history rows"})
                else:
                    rows.append(row)
            progress.progress((i+1)/max(len(scan_symbols),1))
            status.write(f"Checked {i+1:,} / {len(scan_symbols):,}: {sym}")
        progress.empty(); status.empty()
        out = pd.DataFrame(rows)
        if not out.empty:
            if signal_filter == "Above SMA 20":
                out = out[out["Price"] > out["SMA 20"]]
            elif signal_filter == "Above SMA 20 and SMA 50":
                out = out[(out["Price"] > out["SMA 20"]) & (out["Price"] > out["SMA 50"])]
            elif signal_filter == "RSI below 35":
                out = out[out["RSI"] < 35]
            elif signal_filter == "RSI 45–65":
                out = out[out["RSI"].between(45,65)]
            elif signal_filter == "MACD above signal":
                out = out[out["MACD"] > out["MACD signal"]]
            out = out.sort_values(["RSI","Symbol"], ascending=[False,True], na_position="last")
        st.session_state["mi_screen_results"] = out
        st.session_state["mi_screen_failures"] = pd.DataFrame(failures)
    result = st.session_state.get("mi_screen_results", pd.DataFrame())
    if not result.empty:
        st.dataframe(result, use_container_width=True, hide_index=True)
        st.download_button("Download screen CSV", result.to_csv(index=False).encode("utf-8-sig"), "invest_ai_market_screen.csv", "text/csv")
    elif "mi_screen_results" in st.session_state:
        st.info("No instruments matched this screen.")
    failures = st.session_state.get("mi_screen_failures", pd.DataFrame())
    if not failures.empty:
        with st.expander(f"Data gaps / exclusions ({len(failures)})"):
            st.dataframe(failures, use_container_width=True, hide_index=True)

with tab_data:
    st.subheader("Full available market table")
    query = st.text_input("Find by trading code", placeholder="e.g. GP, SQURPHARMA, BATBC")
    view = priced.copy()
    if query.strip():
        view = view[view["symbol"].str.contains(query.strip().upper(), regex=False)]
    preferred = [c for c in ["symbol","ltp","change_pct","ycp","high","low","volume","value","trade","price_source"] if c in view]
    st.dataframe(view[preferred].sort_values("symbol").rename(columns={"symbol":"Symbol","ltp":"LTP (৳)","change_pct":"Change %","ycp":"Yesterday close","high":"High","low":"Low","volume":"Volume","value":"Value (provider unit)","trade":"Trades","price_source":"Price source"}), use_container_width=True, hide_index=True, height=650)
    st.download_button("Download market table CSV", view.to_csv(index=False).encode("utf-8-sig"), "invest_ai_market_snapshot.csv", "text/csv")

st.divider()
st.caption("INVEST-AI BD · Market Intelligence · Research only, not a buy/sell instruction. Verify provider data, instrument eligibility, liquidity and company disclosures before acting.")
