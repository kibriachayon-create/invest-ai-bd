import streamlit as st
from datetime import datetime
from navigation import render_page_header
from common import get_market_snapshot, DHAKA
render_page_header()
st.title("📈 Live DSE Market")
st.caption("Source-reported BDShare/DSE feed. Retrieval time is not proof of trade timestamp.")
if st.button("Refresh market data"): st.cache_data.clear()
with st.spinner("Loading DSE market feeds..."):
    prices, status, info, err = get_market_snapshot()
st.caption(
    f"Feed retrieved at {datetime.now(DHAKA).strftime('%d %b %Y, %I:%M:%S %p')} Dhaka time. "
    "This retrieval timestamp is not the exchange's last-trade date."
)
st.metric("Market status", status)
if err: st.error(err)
if prices.empty: st.warning("No live prices returned by BDShare at this time.")
else:
    valid_all = prices[prices.ltp.notna() & (prices.ltp > 0)].copy()
    current = valid_all[valid_all.price_source.astype(str).str.lower().eq("current trade feed")].copy()
    fallback = valid_all[valid_all.price_source.astype(str).str.lower().str.contains("fallback", na=False)].copy()
    a,b,c = st.columns(3)
    a.metric("Symbols Returned", len(prices))
    b.metric("Verified Current Prices", len(current))
    c.metric("Fallback / Unverified", len(fallback))
    if current.empty:
        st.warning("No verified current-trade prices are available. Gainers, losers and live market rankings are withheld.")
    else:
        if "change" in current:
            gainers = current.sort_values("change", ascending=False).head(10)
            losers = current.sort_values("change").head(10)
            left,right=st.columns(2)
            with left: st.subheader("Top gainers · Current feed"); st.dataframe(gainers, use_container_width=True, hide_index=True)
            with right: st.subheader("Top losers · Current feed"); st.dataframe(losers, use_container_width=True, hide_index=True)
        st.subheader("Verified current-feed shares")
        st.dataframe(current, use_container_width=True, hide_index=True)
        st.download_button("Download verified market CSV", current.to_csv(index=False), "invest_ai_bd_market.csv", "text/csv")
    if not fallback.empty:
        with st.expander("Fallback prices · Unverified"):
            st.caption("These values are shown for diagnostics only and are excluded from live rankings and recommendations.")
            st.dataframe(fallback, use_container_width=True, hide_index=True)
if not info.empty:
    with st.expander("Market information"): st.dataframe(info, use_container_width=True)
