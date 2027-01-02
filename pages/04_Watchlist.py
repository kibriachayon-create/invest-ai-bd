import streamlit as st
from navigation import render_page_header
from common import get_market_snapshot
render_page_header()

st.title("⭐ Watchlist & Price Alerts")
st.caption("Watchlist and alert thresholds are stored in this browser session only; they are not yet persisted across devices.")
prices,_,_,err=get_market_snapshot()
if prices is not None and not prices.empty and "price_source" in prices.columns:
    prices=prices[prices["price_source"].astype(str).str.lower().eq("current trade feed")].copy()
if prices is None or prices.empty:
    st.warning("No verified current-trade prices are available. Watchlist price marks are temporarily unavailable.")
if "watch_symbols" not in st.session_state: st.session_state.watch_symbols=[]
if "watch_alerts" not in st.session_state: st.session_state.watch_alerts={}
all_symbols=sorted(prices.symbol.dropna().astype(str).unique()) if not prices.empty and "symbol" in prices else []
with st.form("add_watch"):
    sym=st.selectbox("Add a symbol",all_symbols) if all_symbols else st.text_input("DSE symbol")
    submitted=st.form_submit_button("Add to watchlist")
if submitted and sym:
    if sym not in st.session_state.watch_symbols: st.session_state.watch_symbols.append(sym)
    st.success(f"{sym} added")
if st.session_state.watch_symbols:
    rows=prices[prices.symbol.isin(st.session_state.watch_symbols)] if not prices.empty else prices
    st.dataframe(rows,use_container_width=True,hide_index=True)
    with st.form("alert_form"):
        target_symbol=st.selectbox("Alert symbol",st.session_state.watch_symbols)
        target=st.number_input("Notify me when price reaches (BDT)",min_value=0.0,step=0.5)
        save=st.form_submit_button("Save threshold")
    if save: st.session_state.watch_alerts[target_symbol]=target
    st.subheader("Configured thresholds")
    st.json(st.session_state.watch_alerts)
    if st.button("Clear watchlist"): st.session_state.watch_symbols=[]; st.session_state.watch_alerts={}; st.rerun()
else: st.info("Your watchlist is empty.")
if err: st.warning(err)
