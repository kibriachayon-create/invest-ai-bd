"""Embedded navigation for INVEST-AI BD."""
import streamlit as st

PAGES = [
    ("pages/05_Portfolio.py", "Portfolio", "💼"),
    ("pages/04_Watchlist.py", "Watchlist", "⭐"),
    ("pages/13_Top_10_Investment_Picks.py", "Top 10 Investment Picks", "🏆"),
    ("pages/1_Stock_Research.py", "Stock Research", "🔎"),
    ("pages/09_Advanced_Screener.py", "Advanced Screener", "🎯"),
    ("pages/11_Financial_Advisor.py", "Financial Advisor", "🤖"),
    ("pages/10_AI_Accuracy.py", "AI Accuracy", "📈"),
    ("pages/Live_Market.py", "Live Market", "⚡"),
    ("pages/12_Market_Intelligence.py", "Market Intelligence", "🧠"),
]

def hide_sidebar():
    st.markdown(
        """
        <style>
        /* Hide the complete Streamlit sidebar, including its navigation and controls. */
        div[data-testid="stSidebar"],
        section[data-testid="stSidebar"],
        [data-testid="stSidebar"],
        [data-testid="stSidebarContent"],
        [data-testid="stSidebarNav"],
        [data-testid="stSidebarUserContent"] {
            display: none !important;
            visibility: hidden !important;
            width: 0 !important;
            min-width: 0 !important;
            max-width: 0 !important;
            flex: 0 0 0 !important;
            transform: translateX(-100%) !important;
        }
        [data-testid="stSidebarCollapseButton"],
        [data-testid="collapsedControl"],
        [data-testid="stSidebarCollapsedControl"],
        header button[kind="header"] {
            display: none !important;
            visibility: hidden !important;
        }
        /* Let the main page use the full viewport after the sidebar is removed. */
        [data-testid="stAppViewContainer"] > .main,
        section.main {
            margin-left: 0 !important;
            width: 100% !important;
        }
        [data-testid="stAppViewContainer"] .main .block-container {
            max-width: 1500px; padding-top: 1.35rem;
        }
        [data-testid="stPageLink"] a {
            display: flex; align-items: center; min-height: 58px;
            padding: .8rem 1rem; border: 1px solid rgba(128,128,128,.24);
            border-radius: 12px; background: rgba(128,128,128,.045);
            text-decoration: none !important; transition: border-color .15s ease, background .15s ease;
        }
        [data-testid="stPageLink"] a:hover {
            border-color: rgba(22,163,74,.7); background: rgba(22,163,74,.07);
        }
        @media (max-width: 640px) {
            [data-testid="stAppViewContainer"] .main .block-container {
                padding-left: .85rem; padding-right: .85rem;
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

def render_page_header():
    hide_sidebar()
    st.page_link("app.py", label="Dashboard", icon="🏠")

def _render_link_group(title, entries, columns=2):
    st.markdown(f"#### {title}")
    cols = st.columns(columns, gap="small")
    for index, (path, label, icon) in enumerate(entries):
        with cols[index % columns]:
            st.page_link(path, label=label, icon=icon, use_container_width=True)

def render_dashboard_navigation():
    hide_sidebar()
    st.markdown("### Explore INVEST-AI BD")
    st.caption("Choose a workspace. All existing research and portfolio pages remain available.")
    _render_link_group("My Investment", PAGES[:3], columns=3)
    _render_link_group("Research & Discovery", PAGES[3:5], columns=2)
    _render_link_group("AI Advisory", PAGES[5:7], columns=2)
    _render_link_group("Market Intelligence", PAGES[7:9], columns=2)
