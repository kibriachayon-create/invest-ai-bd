import streamlit as st
from navigation import render_page_header
from common import get_market_snapshot
render_page_header()
st.title("📈 Live DSE Market")
st.caption("Source-reported BDShare/DSE feed. Retrieval time is not proof of trade timestamp.")
if st.button("Refresh market data"): st.cache_data.clear()
with st.spinner("Loading DSE market feeds..."):
    prices, status, info, err = get_market_snapshot()
st.metric("Market status", status)
if err: st.error(err)
if prices.empty: st.warning("No live prices returned by BDShare at this time.")
else:
    valid = prices[prices.ltp.notna() & (prices.ltp > 0)].copy()
    a,b,c = st.columns(3); a.metric("Symbols", len(prices)); b.metric("Valid prices", len(valid)); c.metric("Fallback rows", int(prices.price_source.astype(str).str.contains("Fallback").sum()))
    if "change" in valid:
        gainers = valid.sort_values("change", ascending=False).head(10)
        losers = valid.sort_values("change").head(10)
        left,right=st.columns(2)
        with left: st.subheader("Top gainers"); st.dataframe(gainers, use_container_width=True, hide_index=True)
        with right: st.subheader("Top losers"); st.dataframe(losers, use_container_width=True, hide_index=True)
    st.subheader("All available shares"); st.dataframe(valid, use_container_width=True, hide_index=True)
    st.download_button("Download market CSV", valid.to_csv(index=False), "invest_ai_bd_market.csv", "text/csv")
if not info.empty:
    with st.expander("Market information"): st.dataframe(info, use_container_width=True)
