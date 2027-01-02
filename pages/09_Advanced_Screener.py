import streamlit as st
from navigation import render_page_header
import pandas as pd
from common import get_market_snapshot
render_page_header()

st.title("🎯 Advanced Market Screener")
st.caption("Filter the currently returned BDShare market snapshot. This is a live-feed screener, not a forecast.")
if st.button("Refresh screener data"): st.cache_data.clear()
prices, status, _, err = get_market_snapshot()
if err: st.error(err)
if prices.empty: st.warning("No market data available right now."); st.stop()
df=prices.copy()
for col in ["change","volume","value","trade","ltp"]:
    if col not in df: df[col]=float("nan")
    df[col]=pd.to_numeric(df[col],errors="coerce")
with st.expander("Screening filters", expanded=True):
    c1,c2,c3=st.columns(3)
    min_price=c1.number_input("Minimum price",min_value=0.0,value=0.0,step=1.0)
    min_volume=c2.number_input("Minimum volume",min_value=0,value=0,step=1000)
    change_floor=c3.number_input("Minimum % change",value=-100.0,step=0.5)
    change_ceiling=st.number_input("Maximum % change",value=100.0,step=0.5)
filtered=df[df.ltp.ge(min_price)&df.volume.fillna(0).ge(min_volume)&df.change.fillna(-999).between(change_floor,change_ceiling)]
st.metric("Matching symbols",len(filtered))
st.dataframe(filtered.sort_values("change",ascending=False),use_container_width=True,hide_index=True)
st.download_button("Export screened shares",filtered.to_csv(index=False),"invest_ai_bd_screener.csv","text/csv")
