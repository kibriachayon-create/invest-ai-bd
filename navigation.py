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
    ("pages/14_Personal_Intelligence.py", "Personal Intelligence", "🧠"),
    ("pages/Live_Market.py", "Live Market", "⚡"),
    ("pages/12_Market_Intelligence.py", "Market Intelligence", "🧠"),
]


def hide_sidebar():
    """Hide Streamlit's sidebar and keep the app in its dark visual mode."""
    st.markdown(
        """
        <style>
        :root { color-scheme: dark; }
        html, body, [data-testid="stAppViewContainer"], .stApp {
            background: #0b0f19 !important;
            color: #e6edf3 !important;
        }
        [data-testid="stHeader"] {
            background: #0b0f19 !important;
        }

        /* Remove the sidebar itself, its navigation, and every collapse handle. */
        [data-testid="stSidebar"],
        section[data-testid="stSidebar"],
        div[data-testid="stSidebar"],
        [data-testid="stSidebarNav"],
        [data-testid="stSidebarContent"],
        [data-testid="stSidebarUserContent"] {
            display: none !important;
            visibility: hidden !important;
            width: 0 !important;
            min-width: 0 !important;
            max-width: 0 !important;
            flex: 0 0 0 !important;
            transform: translateX(-110%) !important;
        }
        [data-testid="stSidebarCollapseButton"],
        [data-testid="collapsedControl"],
        [data-testid="stSidebarCollapsedControl"],
        button[kind="header"] {
            display: none !important;
            visibility: hidden !important;
        }

        /* Expand the main content to the full viewport. */
        [data-testid="stAppViewContainer"] > .main,
        section.main {
            margin-left: 0 !important;
            width: 100% !important;
        }
        [data-testid="stAppViewContainer"] .main .block-container {
            max-width: 1500px;
            padding-top: 1.35rem;
        }

        /* Restrained dashboard navigation: clear clickable cards, no gradients. */
        [data-testid="stPageLink"] a {
            display: flex;
            align-items: center;
            min-height: 54px;
            padding: .75rem .95rem;
            border: 1px solid #303b4b;
            border-radius: 10px;
            background: #111827;
            color: #e6edf3 !important;
            text-decoration: none !important;
            transition: border-color .15s ease, background .15s ease;
        }
        [data-testid="stPageLink"] a:hover {
            border-color: #4b83c3;
            background: #172235;
        }
        [data-testid="stMarkdown"], [data-testid="stCaptionContainer"] {
            color: #c9d1d9;
        }
        @media (max-width: 640px) {
            [data-testid="stAppViewContainer"] .main .block-container {
                padding: .85rem .75rem 1.5rem;
            }
            [data-testid="stHorizontalBlock"] {
                flex-wrap: wrap !important;
                gap: .55rem !important;
            }
            [data-testid="stHorizontalBlock"] > div {
                flex: 1 1 calc(50% - .3rem) !important;
                min-width: calc(50% - .3rem) !important;
            }
            [data-testid="stMetric"] {
                padding: .65rem .7rem !important;
                border-radius: 9px !important;
            }
            [data-testid="stDataFrame"] {
                max-width: 100% !important;
                overflow-x: auto !important;
            }
            [data-testid="stTabs"] [role="tablist"] {
                overflow-x: auto !important;
                flex-wrap: nowrap !important;
            }
            [data-testid="stTabs"] button[role="tab"] {
                white-space: nowrap !important;
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    theme = st.radio("Theme", ["Dark", "Light"], horizontal=True, key="invest_ai_theme")
    if theme == "Light":
        st.markdown(
            """
            <style>
            :root { color-scheme: light; }
            html, body, [data-testid="stAppViewContainer"], .stApp {
                background: #f5f7fb !important;
                color: #172033 !important;
            }
            [data-testid="stHeader"] { background: #f5f7fb !important; }
            [data-testid="stAppViewContainer"] .main .block-container { color: #172033 !important; }
            [data-testid="stMarkdown"], [data-testid="stCaptionContainer"],
            [data-testid="stText"], p, li, label, h1, h2, h3, h4 {
                color: #253047 !important;
            }
            [data-testid="stMetric"], .stAlert, div[data-testid="stExpander"] {
                background: #ffffff !important;
                color: #172033 !important;
                border: 1px solid #d7deea !important;
                border-radius: 10px !important;
            }
            [data-testid="stDataFrame"] { background: #ffffff !important; }
            [data-testid="stPageLink"] a {
                background: #ffffff !important;
                color: #172033 !important;
                border-color: #d7deea !important;
            }
            [data-testid="stPageLink"] a:hover {
                background: #edf3fb !important;
                border-color: #7aa5dc !important;
            }
            .stButton > button {
                background: #eaf1fb !important;
                color: #17365f !important;
                border: 1px solid #b9cbe3 !important;
            }
            input, textarea, [data-baseweb="select"] > div {
                background: #ffffff !important;
                color: #172033 !important;
            }
            [data-testid="stTabs"] button[role="tab"] { color: #253047 !important; }
            </style>
            """,
            unsafe_allow_html=True,
        )


def render_page_header():
    hide_sidebar()
    nav_top = st.columns(2, gap="small")
    primary_links = [
        ("app.py", "Dashboard", "🏠"),
        ("pages/05_Portfolio.py", "Portfolio", "💼"),
        ("pages/04_Watchlist.py", "Watchlist", "⭐"),
        ("pages/13_Top_10_Investment_Picks.py", "Top 10 Picks", "🏆"),
        ("pages/1_Stock_Research.py", "Stock Research", "🔎"),
    ]
    for index, (path, label, icon) in enumerate(primary_links):
        with nav_top[index % 2]:
            st.page_link(path, label=label, icon=icon, use_container_width=True)
    with st.expander("More Workspaces", expanded=False):
        _render_link_group("Research, AI & Market", PAGES[4:], columns=2)
    st.divider()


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
    _render_link_group("AI Advisory", PAGES[5:8], columns=2)
    _render_link_group("Market Intelligence", PAGES[8:10], columns=2)
