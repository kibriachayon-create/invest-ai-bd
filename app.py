
import streamlit as st
import pandas as pd
import plotly.express as px
from datetime import datetime
from zoneinfo import ZoneInfo

st.set_page_config(
    page_title="INVEST-AI BD",
    page_icon="📈",
    layout="wide"
)

st.title("📈 INVEST-AI BD")
st.caption("Bangladesh Stock Market Intelligence")

st.markdown("""
<style>
.block-container {
    padding-top: 1rem;
    padding-bottom: 2rem;
}
[data-testid="stMetric"] {
    background: rgba(128,128,128,.08);
    padding: 12px;
    border-radius: 12px;
}
</style>
""", unsafe_allow_html=True)


@st.cache_data(ttl=60, show_spinner=False)
def load_stock_data():
    from bdshare import get_current_trade_data
    return get_current_trade_data()


@st.cache_data(ttl=300, show_spinner=False)
def load_market_data():
    from bdshare import get_market_info
    return get_market_info()


st.subheader("Market Overview")

if st.button("🔄 Refresh DSE Data"):
    st.cache_data.clear()

stock_df = None
market_df = None
errors = []

with st.spinner("Connecting to DSE data sources..."):
    try:
        stock_df = load_stock_data()
        if stock_df is None or stock_df.empty:
            errors.append("Share-price feed returned no records.")
    except Exception as e:
        errors.append(f"Share-price feed: {e}")

    try:
        market_df = load_market_data()
        if market_df is None or market_df.empty:
            errors.append("Market-summary feed returned no records.")
    except Exception as e:
        errors.append(f"Market-summary feed: {e}")


if stock_df is not None and not stock_df.empty:

    st.success(
        f"Share-price feed connected: {len(stock_df)} records returned."
    )

    st.caption(
        "Data retrieved: " +
        datetime.now(ZoneInfo("Asia/Dhaka")).strftime(
            "%d %b %Y, %I:%M:%S %p"
        ) + " Bangladesh time"
    )

    required = ["symbol", "ltp", "change", "volume"]

    missing = [c for c in required if c not in stock_df.columns]

    if missing:
        st.warning("Unexpected data format. Missing columns: " + ", ".join(missing))
    else:
        stock_df = stock_df.copy()

        for col in ["ltp", "change", "volume", "value"]:
            if col in stock_df.columns:
                stock_df[col] = pd.to_numeric(
                    stock_df[col], errors="coerce"
                )

        a, b, c = st.columns(3)

        a.metric("Listed instruments returned", len(stock_df))

        if "value" in stock_df.columns:
            turnover = stock_df["value"].sum()
            b.metric("Aggregate traded value", f"{turnover:,.2f}")
        else:
            b.metric("Aggregate traded value", "Unavailable")

        positive = (stock_df["change"] > 0).sum()
        negative = (stock_df["change"] < 0).sum()

        c.metric("Advancers / Decliners", f"{positive} / {negative}")

        st.divider()

        st.subheader("DSE Stock Screener")

        search = st.text_input(
            "Search company or trading symbol",
            placeholder="Example: GP, BATBC, BRACBANK"
        )

        filtered = stock_df.copy()

        if search:
            filtered = filtered[
                filtered["symbol"].astype(str).str.contains(
                    search, case=False, na=False
                )
            ]

        columns = [
            c for c in [
                "symbol", "ltp", "high", "low",
                "close", "ycp", "change",
                "trade", "value", "volume"
            ] if c in filtered.columns
        ]

        st.dataframe(
            filtered[columns],
            use_container_width=True,
            hide_index=True
        )

        st.subheader("Individual Stock Research")

        symbols = sorted(
            stock_df["symbol"].dropna().astype(str).unique()
        )

        selected = st.selectbox("Select a stock", symbols)

        selected_row = stock_df[
            stock_df["symbol"].astype(str) == selected
        ]

        if not selected_row.empty:
            row = selected_row.iloc[0]

            x, y, z = st.columns(3)

            if "ltp" in row:
                x.metric("Last traded price", row["ltp"])

            if "change" in row:
                y.metric("Price change", row["change"])

            if "volume" in row:
                z.metric("Volume", f"{row['volume']:,.0f}")

else:
    st.error("Unable to retrieve share-price data.")
    st.info("Please retry later. No sample prices will be presented as live data.")


st.divider()
st.subheader("DSE Market History")

if market_df is not None and not market_df.empty:

    st.success("Market-summary data retrieved.")

    st.dataframe(
        market_df.tail(10),
        use_container_width=True,
        hide_index=True
    )

    index_col = next(
        (c for c in market_df.columns if "DSEX" in str(c).upper()),
        None
    )

    date_col = next(
        (c for c in market_df.columns if "DATE" in str(c).upper()),
        None
    )

    if index_col and date_col:
        chart_df = market_df.copy()
        chart_df[date_col] = pd.to_datetime(
            chart_df[date_col], errors="coerce"
        )
        chart_df[index_col] = pd.to_numeric(
            chart_df[index_col], errors="coerce"
        )
        chart_df = chart_df.dropna(
            subset=[date_col, index_col]
        ).sort_values(date_col)

        if not chart_df.empty:
            fig = px.line(
                chart_df,
                x=date_col,
                y=index_col,
                title="DSEX Historical Trend"
            )
            st.plotly_chart(fig, use_container_width=True)

else:
    st.warning("DSE market history is currently unavailable.")


if errors:
    with st.expander("Data connection diagnostics"):
        for error in errors:
            st.write(error)


st.divider()

st.caption(
    "INVEST-AI BD | Phase 2 | DSE data validation in progress. "
    "Retrieved data is not independently guaranteed to be real-time. "
    "Verify market prices before trading."
)
