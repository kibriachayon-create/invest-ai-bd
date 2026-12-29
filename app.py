"""INVEST-AI BD — mobile-first DSE research terminal."""
from datetime import datetime
from zoneinfo import ZoneInfo
import pandas as pd
import streamlit as st
from common import bd_functions, norm_prices
from ui_theme import render_shell

st.set_page_config(page_title="INVEST-AI BD | DSE Research Terminal",page_icon="📈",layout="wide",initial_sidebar_state="expanded")
render_shell("Overview")
st.title("Bangladesh Market Intelligence")
st.caption("A unified research workspace for Dhaka Stock Exchange investors.")
fns,err=bd_functions()
@st.cache_data(ttl=90,show_spinner=False)
def snapshot():
    f,e=bd_functions()
    if e:return pd.DataFrame(),None,e
    try:
        raw=f["get_current_trade_data"]()
        df=norm_prices(raw)
        if df.empty:
            raw=f["get_last_trade_price_data"]();df=norm_prices(raw)
        return df,None,None if not df.empty else "The provider returned no current prices."
    except Exception as exc:return pd.DataFrame(),None,f"{type(exc).__name__}: {exc}"
with st.spinner("Loading latest available DSE snapshot…"):
    prices,_,error=snapshot()
if error: st.warning(f"Market feed unavailable: {error}. Other research pages remain accessible.")
if not prices.empty:
    for col in ("change","volume","trade","value","ltp","ycp"):
        if col in prices:prices[col]=pd.to_numeric(prices[col],errors="coerce")
    if "change" in prices and "ycp" in prices:
        prices["change_pct"]=prices.apply(lambda r: (r["change"]/r["ycp"]*100) if pd.notna(r["change"]) and pd.notna(r["ycp"]) and r["ycp"] else None,axis=1)
    adv=int((prices.change>0).sum()) if "change" in prices else 0
    dec=int((prices.change<0).sum()) if "change" in prices else 0
    unchanged=int((prices.change==0).sum()) if "change" in prices else 0
    cols=st.columns(4)
    cols[0].metric("Priced symbols",f"{len(prices):,}")
    cols[1].metric("Advancers",f"{adv:,}")
    cols[2].metric("Decliners",f"{dec:,}")
    cols[3].metric("Unchanged",f"{unchanged:,}")
    left,right=st.columns(2)
    with left:
        st.subheader("Top gainers")
        if "change_pct" in prices:
            st.dataframe(prices.sort_values("change_pct",ascending=False)[["symbol","ltp","change_pct"]].head(10).rename(columns={"symbol":"Symbol","ltp":"LTP ৳","change_pct":"Change %"}),use_container_width=True,hide_index=True)
    with right:
        st.subheader("Top decliners")
        if "change_pct" in prices:
            st.dataframe(prices.sort_values("change_pct")[["symbol","ltp","change_pct"]].head(10).rename(columns={"symbol":"Symbol","ltp":"LTP ৳","change_pct":"Change %"}),use_container_width=True,hide_index=True)
    st.caption("Feed retrieval time is not necessarily the exchange's official last-trade timestamp.")
st.divider()
st.subheader("Research workspace")
cards=[
("📈 Charts & Market","Candlestick charts, indicators, breadth, comparison and technical screener.","pages/12_Market_Intelligence.py"),
("🔎 Stock Research","Company fundamentals, disclosures, charts and news.","pages/1_Stock_Research.py"),
("🏆 Top 10 Picks","Fundamental, technical and combined research rankings.","pages/13_Top_10_Investment_Picks.py"),
("✦ AI Financial Desk","Ask about companies, Bangladesh macroeconomics, policy and markets.","pages/14_AI_Financial_Assistant.py"),
("🏦 Shareholding Flows","Compare reported monthly institutional and other ownership changes.","pages/15_Institutional_Movements.py"),
("💼 Portfolio Manager","Track holdings, profit/loss and AI-assisted position reviews.","pages/16_Portfolio_Advisor.py"),
]
for start in range(0,len(cards),3):
    row=st.columns(3)
    for col,item in zip(row,cards[start:start+3]):
        with col:
            with st.container(border=True):
                st.markdown(f"### {item[0]}")
                st.write(item[1])
                st.page_link(item[2],label="Open workspace",use_container_width=True)
st.divider()
st.caption(f"Last page load: {datetime.now(ZoneInfo('Asia/Dhaka')).strftime('%d %b %Y, %I:%M %p')} · Asia/Dhaka")
st.warning("Research and decision support only. Verify market data, disclosures, liquidity, corporate actions and execution conditions before investing.")
