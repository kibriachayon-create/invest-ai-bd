"""INVEST-AI BD — restrained institutional interface."""
import streamlit as st

def render_shell(active="Dashboard"):
    # Keep the familiar dark research-terminal appearance, without oversized
    # hero gradients, decorative cards, or a redesigned navigation layout.
    if "invest_theme" not in st.session_state:
        st.session_state["invest_theme"] = "Dark"

    with st.sidebar:
        st.markdown("## 📈 INVEST-AI BD")
        st.caption("DSE MARKET INTELLIGENCE")
        st.radio(
            "Appearance",
            ["Dark", "Light"],
            horizontal=True,
            key="invest_theme",
            label_visibility="collapsed",
        )

    dark = st.session_state["invest_theme"] == "Dark"
    palette = {
        "bg": "#0b0f19" if dark else "#f5f7fa",
        "surface": "#161b22" if dark else "#ffffff",
        "surface2": "#111827" if dark else "#edf2f7",
        "text": "#e6edf3" if dark else "#17212f",
        "muted": "#9aa8b7" if dark else "#667587",
        "border": "#30363d" if dark else "#d9e0e8",
        "sidebar": "#111827" if dark else "#ffffff",
        "accent": "#55d6d0" if dark else "#1769aa",
        "gold": "#d8b879",
    }
    st.markdown(f"""
    <style>
    .stApp {{ background:{palette['bg']} !important; color:{palette['text']} !important; }}
    [data-testid="stHeader"] {{ background:{palette['bg']} !important; }}
    [data-testid="stSidebar"] {{ background:{palette['sidebar']} !important; border-right:1px solid {palette['border']}; }}
    [data-testid="stSidebar"] * {{ color:{palette['text']}; }}
    .block-container {{ max-width:1500px; padding-top:1.35rem; padding-bottom:2.5rem; }}
    h1,h2,h3,h4 {{ color:{palette['text']} !important; letter-spacing:-.015em; }}
    p, label, [data-testid="stMarkdownContainer"] {{ color:{palette['text']}; }}
    [data-testid="stCaptionContainer"] {{ color:{palette['muted']} !important; }}
    [data-testid="stMetric"] {{
      background:{palette['surface']} !important;
      border:1px solid {palette['border']} !important;
      border-radius:10px !important; padding:12px 15px !important;
    }}
    [data-testid="stMetricLabel"] {{ color:{palette['muted']} !important; }}
    [data-testid="stMetricValue"] {{ color:{palette['text']} !important; }}
    [data-testid="stExpander"], [data-testid="stDataFrame"] {{
      background:{palette['surface']} !important;
      border:1px solid {palette['border']} !important;
      border-radius:10px !important;
    }}
    div.stButton > button, div.stDownloadButton > button {{
      border-radius:8px; min-height:38px; font-weight:600;
      border:1px solid {palette['border']};
    }}
    [data-testid="stPageLink"] a {{
      border:1px solid {palette['border']}; border-radius:9px;
      background:{palette['surface']}; min-height:44px;
    }}
    [data-testid="stPageLink"] a:hover {{
      border-color:{palette['accent']}; color:{palette['accent']};
    }}
    .stTabs [data-baseweb="tab"] {{ color:{palette['muted']}; }}
    .stTabs [aria-selected="true"] {{ color:{palette['accent']} !important; }}
    hr {{ border-color:{palette['border']} !important; }}
    @media(max-width:768px) {{
      .block-container {{ padding:1rem .8rem 2rem !important; }}
      h1 {{ font-size:1.65rem !important; }}
      h2 {{ font-size:1.35rem !important; }}
      [data-testid="stMetric"] {{ padding:9px !important; }}
      [data-testid="stMetricValue"] {{ font-size:1.1rem !important; }}
    }}
    </style>
    """, unsafe_allow_html=True)

    with st.sidebar:
        st.divider()
        st.caption("WORKSPACE")
        links = [
            ("app.py", "Dashboard"),
            ("pages/13_Top_10_Investment_Picks.py", "Top 10 Investment Picks"),
            ("pages/16_Portfolio_Advisor.py", "Portfolio Advisor"),
            ("pages/12_Market_Intelligence.py", "Market Intelligence"),
            ("pages/14_AI_Financial_Assistant.py", "AI Financial Assistant"),
        ]
        for path, label in links:
            if label == active:
                st.markdown(f"**› {label}**")
            else:
                st.page_link(path, label=label)
        with st.expander("More Research"):
            for path, label in [
                ("pages/1_Stock_Research.py", "Stock Research"),
                ("pages/11_Financial_Advisor.py", "Financial Advisor"),
                ("pages/15_Institutional_Movements.py", "Shareholding Movements"),
                ("pages/04_Watchlist.py", "Watchlist"),
                ("pages/10_AI_Accuracy.py", "AI Accuracy"),
            ]:
                st.page_link(path, label=label)
        st.divider()
        st.caption("Private DSE workspace · BDT")
        st.caption("Developer: KIBRIA")
