import streamlit as st
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

st.set_page_config(page_title="Stock Chart", page_icon="📊", layout="wide")
st.title("📊 Stock chart and indicators")


@st.cache_data(ttl=3600, show_spinner=False)
def load_symbols():
    from bdshare import get_current_trading_code
    return sorted(get_current_trading_code()["symbol"].astype(str))


@st.cache_data(ttl=900, show_spinner=False)
def load_history(symbol, start, end):
    from bdshare import get_historical_data
    df = get_historical_data(start, end, symbol).reset_index()
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    for col in ["open", "high", "low", "close", "volume"]:
        df[col] = pd.to_numeric(
            df[col].astype(str).str.replace(",", "", regex=False),
            errors="coerce")
    df = df.dropna(subset=["date", "close"])
    df = df[(df["close"] > 0) & (df["volume"] > 0)]
    return df.drop_duplicates("date").sort_values("date")


def add_indicators(df):
    close = df["close"]
    for n in (20, 50, 200):
        df[f"EMA {n}"] = close.ewm(span=n, adjust=False, min_periods=n).mean()
    change = close.diff()
    gain = change.clip(lower=0).ewm(alpha=1/14, adjust=False, min_periods=14).mean()
    loss = (-change.clip(upper=0)).ewm(alpha=1/14, adjust=False, min_periods=14).mean()
    df["RSI"] = 100 - 100 / (1 + gain / loss)
    df["MACD"] = (close.ewm(span=12, adjust=False).mean()
                  - close.ewm(span=26, adjust=False).mean())
    df["Signal"] = df["MACD"].ewm(span=9, adjust=False).mean()
    middle = close.rolling(20).mean()
    spread = 2 * close.rolling(20).std(ddof=0)
    df["Upper band"] = middle + spread
    df["Lower band"] = middle - spread
    # Compare each day's volume with the 20 days before it
    df["Volume ratio"] = df["volume"] / df["volume"].shift(1).rolling(20).mean()
    return df


try:
    symbols = load_symbols()
    symbol = st.selectbox(
        "Company", symbols,
        index=symbols.index("GP") if "GP" in symbols else 0)
    today = datetime.now(ZoneInfo("Asia/Dhaka")).date()
    with st.spinner("Loading two years of history..."):
        data = load_history(
            symbol, str(today - timedelta(days=730)), str(today))
except Exception as e:
    st.error(f"Could not load data: {type(e).__name__}: {e}")
    st.stop()

if len(data) < 30:
    st.warning(f"Only {len(data)} trading days found. Not enough to analyse.")
    st.stop()

data = add_indicators(data)
last = data.iloc[-1]

st.caption(
    f"{len(data)} trading days, {data['date'].iloc[0]:%d %b %Y} to "
    f"{last['date']:%d %b %Y}. Prices are not adjusted for bonus or rights "
    "shares, which can distort the indicators.")


def text(value, fmt=",.2f"):
    return format(value, fmt) if pd.notna(value) else "Not enough data"


a, b, c = st.columns(3)
a.metric("Last close in history", text(last["close"]))
b.metric("RSI (14)", text(last["RSI"], ".1f"))
c.metric("Volume vs 20-day average", text(last["Volume ratio"], ".1f") + "x")

recent = data.tail(180)
fig = make_subplots(
    rows=4, cols=1, shared_xaxes=True, vertical_spacing=0.03,
    row_heights=[0.5, 0.16, 0.17, 0.17])


def line(column, row):
    fig.add_trace(go.Scatter(x=recent["date"], y=recent[column],
                             name=column), row=row, col=1)


for name in ["close", "EMA 20", "EMA 50", "EMA 200", "Upper band", "Lower band"]:
    line(name, 1)
fig.add_trace(go.Bar(x=recent["date"], y=recent["volume"], name="Volume"),
              row=2, col=1)
line("RSI", 3)
line("MACD", 4)
line("Signal", 4)
fig.update_layout(height=800, margin=dict(l=0, r=0, t=10, b=0),
                  legend=dict(orientation="h", y=-0.08))
st.plotly_chart(fig, use_container_width=True)

spikes = recent[recent["Volume ratio"] >= 3]
st.subheader("Unusual volume days")
if spikes.empty:
    st.write("No day with 3 times normal volume in this period.")
else:
    st.dataframe(
        spikes[["date", "close", "volume", "Volume ratio"]].iloc[::-1],
        use_container_width=True, hide_index=True)
    st.caption("Check DSE news for these dates. A spike alone proves nothing.")

st.caption("Research information only, not a buy or sell recommendation.")
