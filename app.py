"""INVEST-AI BD — private, mobile-first Bangladesh investment workspace."""
from datetime import datetime
from zoneinfo import ZoneInfo
import pandas as pd
import streamlit as st
from common import bd_functions, norm_prices
from ui_theme import render_shell

DHAKA = ZoneInfo("Asia/Dhaka")
st.set_page_config(
    page_title="INVEST-AI BD | Dashboard",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)
render_shell("Dashboard")

now = datetime.now(DHAKA)
st.markdown(
    '<div class="ww-hero"><h2>Invest With Better Information.</h2>'
    '<p>Your personal Bangladesh market research and portfolio workspace.</p></div>',
    unsafe_allow_html=True,
)
st.title("Market Dashboard")
st.caption(f"Bangladesh time: {now.strftime('%A, %d %B %Y · %I:%M %p')}")

@st.cache_data(ttl=90, show_spinner=False)
def snapshot():
    f, err = bd_functions()
    if err:
        return pd.DataFrame(), "Unavailable", err
    try:
        raw = f["get_current_trade_data"]()
        source = "Current trade feed"
        df = norm_prices(raw)
        if df.empty:
            raw = f["get_last_trade_price_data"]()
            df = norm_prices(raw)
            source = "Fallback feed — unverified"
        if df.empty:
            return df, source, "The provider returned no price rows."
        return df, source, None
    except Exception as exc:
        return pd.DataFrame(), "Unavailable", f"{type(exc).__name__}: {exc}"

with st.spinner("Checking the latest available DSE market snapshot…"):
    prices, source, error = snapshot()

if error:
    st.warning(f"Market data unavailable: {error}. Research and portfolio tools remain accessible.")
if not prices.empty:
    for col in ("change", "volume", "trade", "value", "ltp", "ycp"):
        if col in prices:
            prices[col] = pd.to_numeric(prices[col], errors="coerce")
    adv = int((prices["change"] > 0).sum()) if "change" in prices else 0
    dec = int((prices["change"] < 0).sum()) if "change" in prices else 0
    unchanged = int((prices["change"] == 0).sum()) if "change" in prices else 0
    cols = st.columns(4)
    cols[0].metric("Priced Symbols", f"{len(prices):,}")
    cols[1].metric("Advancers", f"{adv:,}")
    cols[2].metric("Decliners", f"{dec:,}")
    cols[3].metric("Unchanged", f"{unchanged:,}")
    left, right = st.columns(2)
    with left:
        st.subheader("Top Gainers")
        if "change" in prices:
            gain = prices.sort_values("change", ascending=False)
            st.dataframe(gain[[c for c in ("symbol", "ltp", "change", "volume") if c in gain]].head(8).rename(
                columns={"symbol":"Symbol","ltp":"LTP ৳","change":"Change ৳","volume":"Volume"}),
                use_container_width=True, hide_index=True)
    with right:
        st.subheader("Top Decliners")
        if "change" in prices:
            loss = prices.sort_values("change")
            st.dataframe(loss[[c for c in ("symbol", "ltp", "change", "volume") if c in loss]].head(8).rename(
                columns={"symbol":"Symbol","ltp":"LTP ৳","change":"Change ৳","volume":"Volume"}),
                use_container_width=True, hide_index=True)
    st.caption(f"Price source: {source} · Retrieved: {now.strftime('%d %b %Y, %I:%M %p')} Dhaka time.")
    st.caption("Retrieval time is not the exchange's official last-trade time. The latest trading date is shown only when supplied and verified by the provider.")
else:
    st.info("The dashboard will populate market indicators when the DSE provider returns usable price data.")

st.divider()
st.subheader("Your Two Core Workspaces")
st.caption("Portfolio management and new investment opportunities have equal priority.")
a, b = st.columns(2)
with a:
    st.markdown('<div class="ww-card"><div>▣ &nbsp; PORTFOLIO</div><h3>Manage Your Holdings</h3><p>Track transactions, market value, profit and loss, concentration, risk checks and evidence-led AI position reviews.</p></div>', unsafe_allow_html=True)
    st.page_link("pages/16_Portfolio_Advisor.py", label="Open Portfolio", icon="▣", use_container_width=True)
with b:
    st.markdown('<div class="ww-card"><div>✦ &nbsp; INVESTMENT IDEAS</div><h3>Find Better Opportunities</h3><p>Review the balanced Top 10 shortlist using fundamental quality, technical trend and liquidity evidence.</p></div>', unsafe_allow_html=True)
    st.page_link("pages/13_Top_10_Investment_Picks.py", label="Explore Investment Ideas", icon="✦", use_container_width=True)

st.divider()
st.subheader("Research & Intelligence")
cards = [
    ("Economic Intelligence", "Market breadth, price charts, technical indicators, stock comparison and screening.", "pages/12_Market_Intelligence.py", "◫"),
    ("AI Assistant", "Ask about DSE companies, Bangladesh finance, banking, monetary policy and the economy.", "pages/14_AI_Financial_Assistant.py", "✧"),
    ("Shareholding Flows", "Review reported monthly changes in institutional, director, government, foreign and public ownership.", "pages/15_Institutional_Movements.py", "🏦"),
    ("Stock Research", "Explore company fundamentals, disclosures, financials, charts and news.", "pages/1_Stock_Research.py", "🔎"),
]
for start in range(0, len(cards), 2):
    row = st.columns(2)
    for col, item in zip(row, cards[start:start+2]):
        with col:
            st.markdown(f'<div class="ww-card"><div>{item[3]} &nbsp; RESEARCH</div><h3>{item[0]}</h3><p>{item[1]}</p></div>', unsafe_allow_html=True)
            st.page_link(item[2], label=f"Open {item[0]}", use_container_width=True)

st.divider()
st.caption("INVEST-AI BD · Private personal workspace · Developer: KIBRIA")
st.caption("Decision support only. Verify source freshness, exchange disclosures, liquidity, corporate actions and execution conditions before investing.")
