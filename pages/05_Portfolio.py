import streamlit as st
import pandas as pd
from common import get_market_snapshot
st.title("💼 Portfolio Tracker")
st.caption("Manual portfolio tracker. Holdings are stored in the current Streamlit session, not sent to a broker.")
if "portfolio" not in st.session_state: st.session_state.portfolio=[]
prices,_,_,err=get_market_snapshot()
with st.form("holding_form"):
    symbol=st.text_input("DSE symbol (e.g. GP)").strip().upper()
    qty=st.number_input("Quantity",min_value=1,step=1)
    avg=st.number_input("Average purchase price (BDT)",min_value=0.0,step=0.5)
    add=st.form_submit_button("Add holding")
if add and symbol and avg>0:
    st.session_state.portfolio.append({"symbol":symbol,"quantity":qty,"avg_cost":avg}); st.success("Holding added")
if st.session_state.portfolio:
    pf=pd.DataFrame(st.session_state.portfolio)
    if not prices.empty and "symbol" in prices: pf=pf.merge(prices[["symbol","ltp"]].drop_duplicates("symbol"),on="symbol",how="left")
    else: pf["ltp"]=float("nan")
    pf["invested_value"]=pf.quantity*pf.avg_cost; pf["market_value"]=pf.quantity*pf.ltp; pf["unrealized_pnl"]=pf.market_value-pf.invested_value
    st.dataframe(pf,use_container_width=True,hide_index=True)
    a,b,c=st.columns(3); a.metric("Invested (BDT)",f"{pf.invested_value.sum():,.2f}"); b.metric("Market value (BDT)",f"{pf.market_value.sum():,.2f}"); c.metric("Unrealized P/L (BDT)",f"{pf.unrealized_pnl.sum():,.2f}")
    st.download_button("Export portfolio CSV",pf.to_csv(index=False),"portfolio.csv","text/csv")
    if st.button("Clear portfolio"): st.session_state.portfolio=[]; st.rerun()
else: st.info("Add your first holding above.")
if err: st.warning(err)
