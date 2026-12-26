import streamlit as st

st.set_page_config(page_title="INVEST-AI BD", page_icon="📈", layout="wide")

pages = [
    st.Page("pages/01_Dashboard.py", title="Dashboard & Technical Ranking", icon="📊", default=True),
    st.Page("pages/02_Live_Market.py", title="Live Market", icon="📈"),
    st.Page("pages/03_Stock_Explorer.py", title="Stock Explorer", icon="🔎"),
    st.Page("pages/04_Watchlist.py", title="Watchlist & Alerts", icon="⭐"),
    st.Page("pages/05_Portfolio.py", title="Portfolio Tracker", icon="💼"),
    st.Page("pages/06_AI_Assistant.py", title="Private AI Assistant", icon="🤖"),
    st.Page("pages/07_Settings.py", title="Settings & Diagnostics", icon="⚙️"),
    st.Page("pages/08_Fundamentals_News.py", title="Fundamentals & News", icon="📰"),
    st.Page("pages/09_Advanced_Screener.py", title="Advanced Screener", icon="🎯"),
]

st.navigation(pages).run()
