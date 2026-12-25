import streamlit as st
import pandas as pd
import plotly.express as px
from datetime import datetime, timedelta
from importlib.metadata import version
from zoneinfo import ZoneInfo

DHAKA = ZoneInfo("Asia/Dhaka")

st.set_page_config(page_title="INVEST-AI BD", page_icon="📈", layout="wide")
st.title("📈 INVEST-AI BD")
st.caption("DSE Market Intelligence | Data validation")


def now_text():
    return datetime.now(DHAKA).strftime("%d %b %Y, %I:%M:%S %p")


def safe_call(function_name, *args):
    """Run one BDShare function. Returns (data, error, time retrieved)."""
    try:
        import bdshare
        data = getattr(bdshare, function_name)(*args)
        return data, None, now_text()
    except Exception as e:
        return None, f"{function_name}: {type(e).__name__}: {e}", now_text()


@st.cache_data(ttl=60, show_spinner=False)
def fetch_live(function_name):
    return safe_call(function_name)


@st.cache_data(ttl=300, show_spinner=False)
def fetch_slow(function_name, *args):
    return safe_call(function_name, *args)


def to_number(series):
    text = series.astype(str).str.replace(",", "", regex=False)
    return pd.to_numeric(text, errors="coerce")


def prepare(df):
    """Standardise symbol and LTP. Invalid or zero LTP becomes empty."""
    if df is None or df.empty or "symbol" not in df.columns:
        return pd.DataFrame(columns=["symbol", "ltp"])
    df = df.copy()
    df["symbol"] = df["symbol"].astype(str).str.strip().str.upper()
    if "ltp" not in df.columns:
        df["ltp"] = None
    df["ltp"] = to_number(df["ltp"])
    df["ltp"] = df["ltp"].where((df["ltp"] > 0) & (df["ltp"] < float("inf")))
    return df.drop_duplicates("symbol", keep="last")


def combine(main, fallback):
    main = prepare(main)
    backup = prepare(fallback)[["symbol", "ltp"]]
    backup = backup.rename(columns={"ltp": "fallback_ltp"})

    # Outer merge keeps symbols even if one feed fails
    result = main.merge(backup, on="symbol", how="outer")
    main_ltp = to_number(result["ltp"])
    backup_ltp = to_number(result["fallback_ltp"])

    result["ltp"] = main_ltp.fillna(backup_ltp)
    result["price_source"] = "Unavailable"
    result.loc[backup_ltp.notna(), "price_source"] = "Fallback (unverified)"
    result.loc[main_ltp.notna(), "price_source"] = "Current trade feed"
    return result


def parse_dates(series):
    text = series.astype(str).str.strip()
    iso = text.str.match(r"^\d{4}-")
    dates = pd.to_datetime(text.where(iso), errors="coerce")
    other = pd.to_datetime(text.where(~iso), errors="coerce", dayfirst=True)
    return dates.fillna(other)


if st.button("Refresh DSE Data"):
    st.cache_data.clear()

with st.spinner("Checking DSE market feeds..."):
    main, main_error, main_time = fetch_live("get_current_trade_data")
    backup, backup_error, backup_time = fetch_live("get_last_trade_price_data")
    status, status_error, _ = fetch_live("get_market_status")
    market, market_error, market_time = fetch_slow("get_market_info")

prices = combine(main, backup)
valid = prices[prices["ltp"].notna()]

st.subheader("Market Overview")
st.write(f"**Market status reported:** {status or 'Unavailable'}")

if not prices.empty:
    a, b, c = st.columns(3)
    a.metric("Instruments returned", len(prices))
    b.metric("Positive prices", len(valid))
    c.metric("Price coverage", f"{len(valid) / len(prices) * 100:.1f}%")
    st.caption(
        f"Retrieved (Bangladesh time): main {main_time}; "
        f"fallback {backup_time}. This is not the trade time."
    )
    st.warning(
        "These feeds do not supply a trade date here. Treat every price "
        "as unverified and do not trade on it."
    )

    st.subheader("DSE Stock Screener")
    search = st.text_input("Search symbol", placeholder="Example: GP, BATBC")
    view = prices
    if search:
        view = prices[prices["symbol"].str.contains(
            search.strip(), case=False, na=False, regex=False)]
    wanted = ["symbol", "ltp", "price_source", "high", "low", "close",
              "ycp", "change", "trade", "value", "volume"]
    st.dataframe(
        view[[col for col in wanted if col in view.columns]],
        use_container_width=True, hide_index=True
    )

    st.subheader("Individual Stock Research")
    selected = st.selectbox("Select a company", sorted(prices["symbol"]))
    row = prices[prices["symbol"] == selected].iloc[0]

    def show(column, label, key, fmt):
        number = pd.to_numeric(row.get(key), errors="coerce")
        column.metric(label, format(number, fmt) if pd.notna(number)
                      else "Unavailable")

    x, y, z = st.columns(3)
    show(x, "Last traded price", "ltp", ",.2f")
    show(y, "Price change", "change", ",.2f")
    show(z, "Volume", "volume", ",.0f")
    st.caption("Price source: " + row["price_source"])

    if st.checkbox("Check dated history for this company"):
        today = datetime.now(DHAKA).date()
        history, history_error, _ = fetch_slow(
            "get_historical_data",
            str(today - timedelta(days=30)), str(today), selected
        )
        if history is None or history.empty:
            st.error(history_error or "No dated records returned.")
        else:
            history = history.reset_index()
            if "date" in history.columns:
                history["date"] = parse_dates(history["date"])
                history = history.dropna(subset=["date"])
                history = history.sort_values("date", ascending=False)
                if not history.empty:
                    latest = history["date"].iloc[0].date()
                    st.info(
                        f"Latest exchange date in history: {latest:%d %b %Y} "
                        f"({(today - latest).days} calendar days ago)"
                    )
            st.write("Historical data columns:", list(history.columns))

            st.dataframe(
                history.head(5),
                use_container_width=True,
                hide_index=True
            )

else:
    st.error("Price data is unavailable. No sample prices are substituted.")

st.divider()
st.subheader("DSE Historical Market Analysis")

if market is not None and not market.empty:
    table = market.copy()
    if not any(str(c).lower() == "date" for c in table.columns):
        table = table.reset_index()
    st.success(f"Historical market records: {len(table)}")
    st.caption(f"Retrieved: {market_time}")
    st.dataframe(table, use_container_width=True, hide_index=True)

    date_col = next((c for c in table.columns
                     if str(c).strip().lower() == "date"), None)
    index_col = next((c for c in table.columns
                      if "dsex" in str(c).lower()), None)

    if date_col and index_col:
        chart = table.copy()
        chart[date_col] = parse_dates(chart[date_col])
        chart[index_col] = to_number(chart[index_col])
        chart = chart.dropna(subset=[date_col, index_col])
        chart = chart.sort_values(date_col)
        if not chart.empty:
            st.plotly_chart(
                px.line(chart, x=date_col, y=index_col,
                        title="DSEX Historical Index"),
                use_container_width=True
            )
            st.caption(
                f"Latest date in data: {chart[date_col].iloc[-1]:%d %b %Y}"
            )
else:
    st.warning("Historical market information unavailable.")

st.divider()
st.subheader("Data Quality Report")
st.write(prices["price_source"].value_counts())

with st.expander("Technical diagnostics", expanded=True):
    try:
        st.write("BDShare version:", version("bdshare"))
    except Exception:
        st.write("BDShare version: not found")
    for name, data in [("Main feed", main), ("Fallback feed", backup)]:
        if data is None:
            st.write(f"{name}: no data")
            continue
        st.write(f"{name}: {len(data)} rows, columns: {list(data.columns)}")
        if "ltp" in data.columns:
            ltp = to_number(data["ltp"])
            st.write(f"{name}: {(ltp == 0).sum()} zero, "
                     f"{ltp.isna().sum()} missing LTP")
        st.write(f"{name} sources:", data.attrs.get("sources", "not reported"))
    for error in [main_error, backup_error, status_error, market_error]:
        if error:
            st.write(error)

st.caption(
    "INVEST-AI BD | Phase 2 | Data validation mode. "
    "Not an automated buy/sell recommendation system."
)
