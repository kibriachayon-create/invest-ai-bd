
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
st.caption("DSE Market Intelligence | Data validation")

@st.cache_data(ttl=60, show_spinner=False)
def load_prices():
    from bdshare import (
        get_current_trade_data,
        get_last_trade_price_data
    )

    main = get_current_trade_data()
    fallback = get_last_trade_price_data()

    return main, fallback

@st.cache_data(ttl=300, show_spinner=False)
def load_market():
    from bdshare import get_market_info
    return get_market_info()

def clean_prices(main, fallback):

    if main is None:
        main = pd.DataFrame()

    main = main.copy()

    if fallback is None:
        fallback = pd.DataFrame()

    fallback = fallback.copy()

    if "symbol" not in main.columns:
        main = pd.DataFrame(columns=["symbol", "ltp"])

    if "symbol" not in fallback.columns:
        fallback = pd.DataFrame(columns=["symbol", "ltp"])

    for df in [main, fallback]:
        if not df.empty:
            df["symbol"] = df["symbol"].astype(str).str.strip()

    for df in [main, fallback]:
        if "ltp" in df.columns:
            df["ltp"] = pd.to_numeric(
                df["ltp"], errors="coerce"
            )

    if "ltp" not in main.columns:
        main["ltp"] = pd.NA

    if "ltp" not in fallback.columns:
        fallback["ltp"] = pd.NA

    # Use fallback LTP only where the main feed
    # does not contain a valid positive price.
    fallback_prices = (
        fallback[["symbol", "ltp"]]
        .dropna(subset=["symbol"])
        .drop_duplicates("symbol", keep="last")
        .rename(columns={"ltp": "fallback_ltp"})
    )

    result = main.merge(
        fallback_prices,
        on="symbol",
        how="left"
    )

    result["main_ltp"] = result["ltp"]

    invalid = (
        result["main_ltp"].isna()
        | (result["main_ltp"] <= 0)
    )

    result["ltp"] = result["main_ltp"].where(
        ~invalid,
        result["fallback_ltp"]
    )

    result["price_source"] = "Main feed"

    result.loc[
        invalid & result["ltp"].notna()
        & (result["ltp"] > 0),
        "price_source"
    ] = "Fallback feed"

    result.loc[
        result["ltp"].isna() | (result["ltp"] <= 0),
        "price_source"
    ] = "Unavailable"

    return result


st.subheader("Market Overview")

if st.button("Refresh DSE Data"):
    st.cache_data.clear()

prices = pd.DataFrame()
market = pd.DataFrame()
errors = []

with st.spinner("Checking DSE market feeds..."):

    try:
        main, fallback = load_prices()
        prices = clean_prices(main, fallback)
    except Exception as e:
        errors.append("Price feed error: " + str(e))

    try:
        market = load_market()
    except Exception as e:
        errors.append("Market history error: " + str(e))


if not prices.empty:

    valid = prices[
        prices["ltp"].notna() & (prices["ltp"] > 0)
    ]

    a, b, c = st.columns(3)

    a.metric("Instruments returned", len(prices))

    b.metric("Valid prices", len(valid))

    c.metric(
        "Price coverage",
        f"{len(valid)/len(prices)*100:.1f}%"
    )

    st.caption(
        "Retrieved: " +
        datetime.now(
            ZoneInfo("Asia/Dhaka")
        ).strftime("%d %b %Y, %I:%M:%S %p")
        + " Bangladesh time"
    )

    if valid.empty:
        st.error(
            "No verified positive prices available. "
            "Do not use this feed for trading."
        )
    else:
        st.success(
            f"{len(valid)} instruments have positive prices."
        )

    st.divider()
    st.subheader("DSE Stock Screener")

    search = st.text_input(
        "Search company or symbol",
        placeholder="Example: GP, BATBC, BRACBANK"
    )

    view = prices.copy()

    if search:
        view = view[
            view["symbol"].str.contains(
                search, case=False, na=False
            )
        ]

    display_cols = [
        c for c in [
            "symbol", "ltp", "high", "low",
            "close", "ycp", "change",
            "trade", "value", "volume",
            "price_source"
        ] if c in view.columns
    ]

    st.dataframe(
        view[display_cols],
        use_container_width=True,
        hide_index=True
    )

    st.divider()
    st.subheader("Individual Stock Research")

    available = sorted(
        valid["symbol"].dropna().unique().tolist()
    )

    if available:

        selected = st.selectbox(
            "Select a company",
            available
        )

        row = valid[
            valid["symbol"] == selected
        ].iloc[0]

        x, y, z = st.columns(3)

        x.metric("Last traded price", f"{row['ltp']:,.2f}")

        if "change" in row and pd.notna(row["change"]):
            y.metric("Price change", f"{row['change']:,.2f}")
        else:
            y.metric("Price change", "Unavailable")

        if "volume" in row and pd.notna(row["volume"]):
            z.metric("Volume", f"{row['volume']:,.0f}")
        else:
            z.metric("Volume", "Unavailable")

        st.caption("Price source: " + row["price_source"])

else:
    st.error("Price data is unavailable.")
    st.warning("No sample prices will be substituted.")


st.divider()
st.subheader("DSE Historical Market Analysis")

if market is not None and not market.empty:

    st.success(
        f"Historical market records: {len(market)}"
    )

    st.dataframe(
        market,
        use_container_width=True,
        hide_index=True
    )

    date_col = next(
        (c for c in market.columns
         if str(c).strip().lower() == "date"),
        None
    )

    index_col = next(
        (c for c in market.columns
         if "dsex index" in str(c).lower()),
        None
    )

    if date_col and index_col:

        chart = market.copy()

        chart[date_col] = pd.to_datetime(
            chart[date_col], errors="coerce",
            dayfirst=True
        )

        chart[index_col] = pd.to_numeric(
            chart[index_col], errors="coerce"
        )

        chart = chart.dropna(
            subset=[date_col, index_col]
        ).sort_values(date_col)

        if not chart.empty:

            fig = px.line(
                chart,
                x=date_col,
                y=index_col,
                title="DSEX Historical Index"
            )

            st.plotly_chart(
                fig,
                use_container_width=True
            )

else:
    st.warning("Historical market information unavailable.")

if errors:
    with st.expander("Technical diagnostics"):
        for error in errors:
            st.write(error)

st.divider()
st.subheader("Data Quality Report")

if not prices.empty:

    if "price_source" in prices.columns:
        st.write(
            prices["price_source"].value_counts()
        )

    st.caption(
        "Positive price does not by itself prove that "
        "the price is current. Exchange session date, "
        "source timestamp and trading status must "
        "also be validated."
    )

st.caption(
    "INVEST-AI BD | Phase 2 | Data validation mode. "
    "Not an automated buy/sell recommendation system."
)
