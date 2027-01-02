"""INVEST-AI BD shared responsive visual system and navigation."""
import streamlit as st
from datetime import datetime
from zoneinfo import ZoneInfo

DHAKA = ZoneInfo("Asia/Dhaka")

def render_shell(active="Dashboard"):
    if "invest_theme" not in st.session_state:
        st.session_state["invest_theme"] = "Light"
    with st.sidebar:
        st.markdown(
            '<div class="ww-brand"><div class="ww-mark">◈</div><div><strong>INVEST-AI BD</strong><span>PERSONAL DSE INTELLIGENCE</span></div></div>',
            unsafe_allow_html=True,
        )
        st.caption("YOUR INVESTMENT WORKSPACE")
        theme = st.radio("Appearance", ["Light", "Dark"], horizontal=True,
                         index=0 if st.session_state["invest_theme"] == "Light" else 1,
                         label_visibility="collapsed")
        st.session_state["invest_theme"] = theme
    dark = st.session_state["invest_theme"] == "Dark"
    p = {
        "bg": "#0b1220" if dark else "#f4f7fb",
        "surface": "#111c2e" if dark else "#ffffff",
        "surface2": "#17243a" if dark else "#f0f5fb",
        "text": "#e8eef8" if dark else "#17263b",
        "muted": "#9aabc2" if dark else "#62748a",
        "border": "#293a52" if dark else "#dce5ef",
        "accent": "#56a6ff",
        "sidebar": "#0d1728" if dark else "#ffffff",
    }
    st.markdown(f"""
    <style>
    :root {{ color-scheme: {'dark' if dark else 'light'}; }}
    .stApp {{ background:{p['bg']}; color:{p['text']}; }}
    [data-testid="stHeader"] {{ background:{p['bg']}; }}
    [data-testid="stSidebar"] {{ background:{p['sidebar']}; border-right:1px solid {p['border']}; }}
    [data-testid="stSidebar"] > div {{ padding-top:1rem; }}
    .block-container {{ max-width:1440px; padding-top:1.6rem; padding-bottom:3rem; }}
    h1,h2,h3 {{ color:{p['text']}; letter-spacing:-.025em; }}
    p, label, [data-testid="stMarkdownContainer"] {{ color:{p['text']}; }}
    [data-testid="stCaptionContainer"] {{ color:{p['muted']}; }}
    [data-testid="stMetric"] {{ background:{p['surface']}; border:1px solid {p['border']}; border-radius:15px; padding:14px 16px; }}
    [data-testid="stMetricLabel"] {{ color:{p['muted']}; }}
    [data-testid="stMetricValue"] {{ color:{p['text']}; }}
    [data-testid="stExpander"], [data-testid="stDataFrame"] {{ border:1px solid {p['border']}; border-radius:13px; }}
    div.stButton > button, div.stDownloadButton > button, [data-testid="stPageLink"] a {{
      border-radius:11px; min-height:42px; font-weight:600;
    }}
    [data-testid="stPageLink"] a {{ border:1px solid {p['border']}; background:{p['surface']}; }}
    .ww-brand {{ display:flex; align-items:center; gap:11px; padding:13px 10px 17px; }}
    .ww-mark {{ display:grid; place-items:center; width:39px; height:39px; border-radius:12px; background:linear-gradient(135deg,#147de0,#48b6d9); color:white; font-size:23px; }}
    .ww-brand strong {{ display:block; color:{p['text']}; font-size:16px; letter-spacing:-.4px; }}
    .ww-brand span {{ display:block; color:{p['muted']}; font-size:9px; letter-spacing:1.1px; margin-top:3px; }}
    .ww-nav-label {{ color:{p['muted']}; font-size:10px; font-weight:800; letter-spacing:1.4px; margin:15px 0 5px; }}
    .ww-hero {{ background:linear-gradient(115deg,#102d50,#145b8b 62%,#1686a5); color:#fff; border-radius:20px; padding:25px 27px; margin:6px 0 20px; }}
    .ww-hero h2 {{ color:#fff; margin:0 0 6px; font-size:27px; }}
    .ww-hero p {{ color:#d8eaff; margin:0; }}
    .ww-card {{ background:{p['surface']}; border:1px solid {p['border']}; border-radius:16px; padding:17px; min-height:140px; }}
    .ww-card h3 {{ margin:5px 0 7px; font-size:17px; }}
    .ww-card p {{ color:{p['muted']}; font-size:13px; }}
    @media(max-width:768px) {{
      .block-container {{ padding:1rem .8rem 3rem !important; }}
      .ww-hero {{ padding:20px 18px; border-radius:16px; }}
      .ww-hero h2 {{ font-size:22px; }}
      [data-testid="stMetric"] {{ padding:9px !important; }}
      [data-testid="stMetricValue"] {{ font-size:1.15rem !important; }}
      h1 {{ font-size:1.7rem !important; }}
      h2 {{ font-size:1.35rem !important; }}
      [data-testid="stDataFrame"] {{ overflow-x:auto; }}
    }}
    </style>
    """, unsafe_allow_html=True)
    with st.sidebar:
        st.markdown('<div class="ww-nav-label">MAIN WORKSPACE</div>', unsafe_allow_html=True)
        links = [
            ("app.py", "Dashboard", "🏠"),
            ("pages/13_Top_10_Investment_Picks.py", "Investment Ideas", "✦"),
            ("pages/16_Portfolio_Advisor.py", "Portfolio", "▣"),
            ("pages/12_Market_Intelligence.py", "Economic Intelligence", "◫"),
            ("pages/14_AI_Financial_Assistant.py", "AI Assistant", "✧"),
        ]
        for path, label, icon in links:
            if label == active:
                st.markdown(f'<div style="padding:9px 11px;border-radius:10px;background:{p["surface2"]};border:1px solid {p["border"]};font-weight:700;margin:3px 0;">{icon} &nbsp; {label}</div>', unsafe_allow_html=True)
            else:
                st.page_link(path, label=label, icon=icon)
        with st.expander("More Research Tools"):
            extras = [
                ("pages/1_Stock_Research.py","Stock Research","🔎"),
                ("pages/11_Financial_Advisor.py","Investment Advisor","🧭"),
                ("pages/15_Institutional_Movements.py","Shareholding Flows","🏦"),
                ("pages/04_Watchlist.py","Watchlist","☆"),
                ("pages/10_AI_Accuracy.py","AI Accuracy","◎"),
            ]
            for path,label,icon in extras:
                st.page_link(path,label=label,icon=icon)
        st.divider()
        st.caption("Private workspace · BDT · Bangladesh")
        st.caption("Developer: KIBRIA")
