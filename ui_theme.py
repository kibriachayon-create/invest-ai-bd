"""Shared INVEST-AI BD visual system and compact workspace navigation."""
import streamlit as st

def render_shell(active="Overview"):
    st.markdown("""
    <style>
    :root { color-scheme: dark; }
    .stApp { background: #070b12; color: #e8eef7; }
    [data-testid="stHeader"] { background: rgba(7,11,18,.92); border-bottom: 1px solid #182333; }
    [data-testid="stSidebar"] { background: #0b1220; border-right: 1px solid #1d2a3b; }
    [data-testid="stSidebar"] > div { padding-top: 1rem; }
    [data-testid="stMetric"] { background: linear-gradient(145deg,#111d2d,#0d1725); border: 1px solid #23364d; border-radius: 14px; padding: 12px 14px; }
    [data-testid="stMetricLabel"] { color: #9fb0c4; }
    [data-testid="stMetricValue"] { color: #f4f8ff; }
    [data-testid="stExpander"], [data-testid="stDataFrame"] { border: 1px solid #23364d; border-radius: 12px; }
    div.stButton > button, div.stDownloadButton > button { border-radius: 10px; min-height: 42px; }
    div[data-testid="stTextInput"] input, div[data-testid="stNumberInput"] input, div[data-testid="stSelectbox"] div { border-radius: 9px; }
    h1,h2,h3 { letter-spacing: -.025em; }
    .ww-brand { padding: 12px 12px 14px; border: 1px solid #23364d; border-radius: 14px; background: linear-gradient(135deg,#13243a,#0b1524); margin-bottom: 12px; }
    .ww-brand strong { font-size: 18px; color: #f3f7ff; }
    .ww-brand span { color: #8ca8c8; font-size: 11px; letter-spacing: .12em; }
    .ww-section { color:#7893b2; font-size:11px; font-weight:700; letter-spacing:.12em; text-transform:uppercase; margin: 12px 0 4px; }
    @media (max-width: 768px) {
      .block-container { padding: 1rem .75rem 4rem !important; }
      [data-testid="stMetric"] { padding: 9px !important; }
      [data-testid="stMetricValue"] { font-size: 1.25rem !important; }
      h1 { font-size: 1.65rem !important; }
      h2 { font-size: 1.3rem !important; }
      [data-testid="stDataFrame"] { overflow-x: auto; }
      [data-testid="stSidebar"] { min-width: 80vw; }
    }
    </style>
    """, unsafe_allow_html=True)
    with st.sidebar:
        st.markdown('<div class="ww-brand"><strong>◈ INVEST-AI BD</strong><br><span>DSE RESEARCH TERMINAL · 4.10</span></div>', unsafe_allow_html=True)
        st.markdown('<div class="ww-section">Workspace</div>', unsafe_allow_html=True)
        links = [
            ("app.py","Overview","🏠"),
            ("pages/12_Market_Intelligence.py","Charts & Market","📈"),
            ("pages/1_Stock_Research.py","Stock Research","🔎"),
            ("pages/13_Top_10_Investment_Picks.py","Top 10 Picks","🏆"),
            ("pages/11_Financial_Advisor.py","Investment Advisor","🧭"),
            ("pages/14_AI_Financial_Assistant.py","AI Financial Desk","✦"),
            ("pages/15_Institutional_Movements.py","Shareholding Flows","🏦"),
            ("pages/16_Portfolio_Advisor.py","Portfolio Manager","💼"),
            ("pages/04_Watchlist.py","Watchlist","☆"),
            ("pages/10_AI_Accuracy.py","AI Accuracy","◎"),
        ]
        for path,label,icon in links:
            # Keep page rendering resilient if hosted Streamlit cannot resolve
            # a page_link during multipage startup.
            try:
                st.page_link(path, label=label, icon=icon)
            except Exception:
                if st.button(f"{icon}  {label}", key=f"nav_{path}", use_container_width=True):
                    try:
                        st.switch_page(path)
                    except Exception as exc:
                        st.error(f"Unable to open {label}: {exc}")
        st.divider()
        st.caption("Bangladesh equity research · BDT")
