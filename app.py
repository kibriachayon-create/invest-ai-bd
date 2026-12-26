import streamlit as st
import pandas as pd
import ta
import plotly.express as px
from datetime import datetime, timedelta
from importlib.metadata import version
from zoneinfo import ZoneInfo

DHAKA = ZoneInfo("Asia/Dhaka")


st.set_page_config(
    page_title="INVEST-AI BD",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="collapsed"
)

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

    df["symbol"] = (
        df["symbol"]
        .astype(str)
        .str.strip()
        .str.upper()
    )

    if "ltp" not in df.columns:
        df["ltp"] = None

    df["ltp"] = to_number(df["ltp"])

    df["ltp"] = df["ltp"].where(
        (df["ltp"] > 0) & (df["ltp"] < float("inf"))
    )

    df = df[df["symbol"].ne("")].copy()

    return df.drop_duplicates("symbol", keep="last")


def combine(main, fallback):
    main = prepare(main)

    backup = prepare(fallback)[["symbol", "ltp"]]

    backup = backup.rename(
        columns={"ltp": "fallback_ltp"}
    )

    # Outer merge keeps symbols even if one feed fails
    result = main.merge(
        backup,
        on="symbol",
        how="outer"
    )

    main_ltp = to_number(result["ltp"])
    backup_ltp = to_number(result["fallback_ltp"])

    # Main feed gets priority
    result["ltp"] = main_ltp.fillna(backup_ltp)

    # Identify price source
    result["price_source"] = "Unavailable"

    result.loc[
        backup_ltp.notna(),
        "price_source"
    ] = "Fallback (unverified)"

    result.loc[
        main_ltp.notna(),
        "price_source"
    ] = "Current trade feed"

    return result


def validate_prices(prices):

    report = {}

    total = len(prices)

    valid = prices["ltp"].notna().sum()

    missing = total - valid

    main_count = (
        prices["price_source"] == "Current trade feed"
    ).sum()

    fallback_count = (
        prices["price_source"] == "Fallback (unverified)"
    ).sum()

    unavailable_count = (
        prices["price_source"] == "Unavailable"
    ).sum()

    coverage = (
        (valid / total) * 100 if total > 0 else 0
    )

    report["Total instruments"] = total
    report["Valid prices"] = int(valid)
    report["Missing prices"] = int(missing)
    report["Main feed prices"] = int(main_count)
    report["Fallback prices"] = int(fallback_count)
    report["Unavailable prices"] = int(unavailable_count)
    report["Price coverage (%)"] = round(coverage, 2)

    return report



def compare_price_feeds(main, backup):

    main_df = prepare(main)
    backup_df = prepare(backup)

    comparison = main_df[
        ["symbol", "ltp"]
    ].merge(
        backup_df[["symbol", "ltp"]],
        on="symbol",
        how="outer",
        suffixes=("_main", "_backup")
    )

    # Calculate price difference
    comparison["price_difference"] = (
        comparison["ltp_main"] -
        comparison["ltp_backup"]
    ).round(2)

    # Calculate percentage discrepancy
    comparison["discrepancy_pct"] = (
        comparison["price_difference"].abs()
        .div(comparison["ltp_backup"])
        .mul(100)
    ).where(
        comparison["ltp_backup"] > 0
    ).round(2)

    # Identify rows where both feeds have prices
    both_available = (
        comparison["ltp_main"].notna() &
        comparison["ltp_backup"].notna()
    )

    # Create matching status
    comparison["match"] = pd.Series(
        pd.NA,
        index=comparison.index,
        dtype="boolean"
    )

    comparison.loc[both_available, "match"] = (
    comparison.loc[
        both_available, "price_difference"
    ].abs() <= 0.01
)

    return comparison



def parse_dates(series):
    text = series.astype(str).str.strip()

    # Remove empty and missing values
    text = text.replace(["", "NaT", "nan", "None"], pd.NA)

    # Check whether the entire column uses ISO dates
    iso = text.str.match(
        r"^\d{4}-\d{2}-\d{2}",
        na=False
    )

    if iso.all():
        return pd.to_datetime(
            text,
            errors="coerce",
            format="ISO8601"
        )

    # Try day-first interpretation
    day = pd.to_datetime(
        text,
        errors="coerce",
        dayfirst=True
    )

    # Try month-first interpretation
    month = pd.to_datetime(
        text,
        errors="coerce",
        dayfirst=False
    )

    day_valid = day.notna().mean()
    month_valid = month.notna().mean()

    # Avoid silently guessing ambiguous dates
    if day_valid > 0.9 and month_valid > 0.9:
        if not day.equals(month):
            raise ValueError(
                "Ambiguous date format detected. "
                "Please verify the original date format."
            )

    if day_valid >= month_valid:
        return day

    return month


def validate_history_freshness(history, max_age_days=5):

    if history is None or history.empty:
        return False, None, None, "No historical data"

    if "date" not in history.columns:
        return False, None, None, "Date column missing"

    try:
        dates = parse_dates(history["date"])
    except Exception as e:
        return False, None, None, f"Date parsing error: {e}"

    dates = dates.dropna()

    if dates.empty:
        return False, None, None, "No valid historical dates"

    latest_date = dates.max().date()

    today = datetime.now(DHAKA).date()

    age_days = (today - latest_date).days

    if age_days < 0:
        return (
            False, latest_date, age_days,
            "Future-dated historical record"
        )

    if age_days > max_age_days:
        return (
            False, latest_date, age_days,
            "Historical data too old"
        )

    if age_days >= 4:
        return (
            True, latest_date, age_days,
            "Eligible with freshness warning"
        )

    return (
        True, latest_date, age_days,
        "Fresh historical data"
    )


def calculate_technical_indicators(history):

    # Step 1: Check whether historical data exists
    if history is None or history.empty:
        return None, "No historical data available."

    df = history.copy()

    # Step 2: Check required columns
    required = ["date", "close"]

    if not all(col in df.columns for col in required):
        return None, "Required date/close columns missing."

    # Step 3: Clean dates and closing prices
    df["date"] = parse_dates(df["date"])
    df["close"] = to_number(df["close"])

    # Step 4: Remove invalid records
    df = df.dropna(subset=["date", "close"])

    df = df[df["close"] > 0]

    # Step 5: Sort dates from oldest to newest
    df = df.sort_values("date")

    # Step 6: Remove duplicate dates
    df = df.drop_duplicates(subset=["date"], keep="last")

    # Step 7: Calculate Simple Moving Averages
    df["SMA_20"] = df["close"].rolling(
        window=20,
        min_periods=20
    ).mean()

    df["SMA_50"] = df["close"].rolling(
        window=50,
        min_periods=50
    ).mean()

    # Step 8: Calculate Exponential Moving Averages
    df["EMA_20"] = df["close"].ewm(
        span=20,
        adjust=False,
        min_periods=20
    ).mean()

    df["EMA_50"] = df["close"].ewm(
        span=50,
        adjust=False,
        min_periods=50
    ).mean()

        # Step 9: Calculate RSI (14)
    delta = df["close"].diff()

    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)

    avg_gain = gain.ewm(
        alpha=1/14,
        adjust=False,
        min_periods=14
    ).mean()

    avg_loss = loss.ewm(
        alpha=1/14,
        adjust=False,
        min_periods=14
    ).mean()

    rs = avg_gain.div(avg_loss)

    df["RSI_14"] = 100 - (100 / (1 + rs))

    # Handle special cases
    df.loc[
        (avg_loss == 0) & (avg_gain > 0),
        "RSI_14"
    ] = 100

    df.loc[
        (avg_gain == 0) & (avg_loss > 0),
        "RSI_14"
    ] = 0

    df.loc[
        (avg_gain == 0) & (avg_loss == 0),
        "RSI_14"
    ] = 50


       # Step 10: Calculate MACD

    ema_12 = df["close"].ewm(
        span=12,
        adjust=False,
        min_periods=12
    ).mean()

    ema_26 = df["close"].ewm(
        span=26,
        adjust=False,
        min_periods=26
    ).mean()

    df["MACD"] = ema_12 - ema_26

    # Step 11: Calculate MACD Signal Line

    df["MACD_Signal"] = df["MACD"].ewm(
        span=9,
        adjust=False,
        min_periods=9
    ).mean()

    # Step 12: Calculate MACD Histogram

    df["MACD_Histogram"] = (
        df["MACD"] - df["MACD_Signal"]
    )

    # Step 13: Validate MACD output

    macd_columns = [
        "MACD",
        "MACD_Signal",
        "MACD_Histogram"
    ]

    df[macd_columns] = df[macd_columns].replace(
        [float("inf"), float("-inf")],
        pd.NA
    )
    return df, None
def generate_technical_signal(technical):

    if technical is None or technical.empty:
        return {
            "Signal": "Insufficient data",
            "Score": 0,
            "Explanation": "Historical data unavailable."
        }

    latest = technical.iloc[-1]

    required = [
        "RSI_14",
        "MACD",
        "MACD_Signal",
        "SMA_20",
        "SMA_50"
    ]

    if any(pd.isna(latest.get(col)) for col in required):
        return {
            "Signal": "Insufficient data",
            "Score": 0,
            "Explanation": "Not enough historical records."
        }

    score = 0
    reasons = []

    if latest["RSI_14"] < 30:
        score += 1
        reasons.append("RSI indicates oversold conditions.")

    elif latest["RSI_14"] > 70:
        score -= 1
        reasons.append("RSI indicates overbought conditions.")

    if latest["MACD"] > latest["MACD_Signal"]:
        score += 1
        reasons.append("MACD is above its signal line.")

    else:
        score -= 1
        reasons.append("MACD is below its signal line.")

    if latest["SMA_20"] > latest["SMA_50"]:
        score += 1
        reasons.append("Short-term trend is bullish.")

    else:
        score -= 1
        reasons.append("Short-term trend is bearish.")

    if score >= 2:
        signal = "Bullish"

    elif score <= -2:
        signal = "Bearish"

    else:
        signal = "Neutral"

    return {
        "Signal": signal,
        "Score": score,
        "Explanation": " ".join(reasons)
    }

def calculate_stock_score(technical):

    if technical is None or technical.empty:
        return None

    latest = technical.iloc[-1]

    required = [
        "RSI_14",
        "MACD",
        "MACD_Signal",
        "SMA_20",
        "SMA_50",
        "EMA_20",
        "EMA_50"
    ]

    if any(pd.isna(latest.get(col)) for col in required):
        return None

    # Step 1: Individual indicator scores

    rsi = latest["RSI_14"]

    if rsi < 30:
        rsi_score = 1
    elif rsi <= 50:
        rsi_score = -1
    elif rsi <= 70:
        rsi_score = 2
    elif rsi <= 80:
        rsi_score = 0
    else:
        rsi_score = -2

    macd_score = (
        2 if latest["MACD"] > latest["MACD_Signal"]
        else -2
    )

    sma_score = (
        2 if latest["SMA_20"] > latest["SMA_50"]
        else -2
    )

    ema_score = (
        2 if latest["EMA_20"] > latest["EMA_50"]
        else -2
    )

    # Step 2: Calculate total score

    score = (
        rsi_score +
        macd_score +
        sma_score +
        ema_score
    )

    # Step 3: Assign rating

    if score >= 6:
        rating = "Strong Bullish"
    elif score >= 3:
        rating = "Bullish"
    elif score >= -2:
        rating = "Neutral"
    elif score >= -5:
        rating = "Bearish"
    else:
        rating = "Strong Bearish"

    # Step 4: Return detailed scoring

    return {
        "score": score,
        "rating": rating,
        "rsi_score": rsi_score,
        "macd_score": macd_score,
        "sma_score": sma_score,
        "ema_score": ema_score
    }


def rank_dse_stocks(prices):

    if prices is None or prices.empty:
        return pd.DataFrame()

    ranking = []

    for symbol in prices["symbol"].dropna().unique():

        today = datetime.now(DHAKA).date()

        history, error, retrieved = fetch_slow(
            "get_historical_data",
            str(today - timedelta(days=400)),
            str(today),
            symbol
        )

        if history is None or history.empty:
            continue

        history = history.reset_index()

        technical, error = calculate_technical_indicators(
            history
        )

        if technical is None:
            continue

        result = calculate_stock_score(technical)

        if result is None:
            continue

        ranking.append({
            "symbol": symbol,
            "score": result["score"],
            "rating": result["rating"]
        })

    if not ranking:
        return pd.DataFrame()

    ranking_df = pd.DataFrame(ranking)

    ranking_df = ranking_df.sort_values(
        "score",
        ascending=False
    ).reset_index(drop=True)

    ranking_df.insert(
        0,
        "rank",
        range(1, len(ranking_df) + 1)
    )

    return ranking_df

if st.button("Refresh DSE Data"):
    st.cache_data.clear()

with st.spinner("Checking DSE market feeds..."):
    main, main_error, main_time = fetch_live("get_current_trade_data")
    backup, backup_error, backup_time = fetch_live("get_last_trade_price_data")
    status, status_error, _ = fetch_live("get_market_status")
    market, market_error, market_time = fetch_slow("get_market_info")

prices = combine(main, backup)

# Convert activity fields into numbers safely
trade_count = to_number(
    prices.get("trade", pd.Series(index=prices.index, dtype="object"))
)

trading_value = to_number(
    prices.get("value", pd.Series(index=prices.index, dtype="object"))
)

trading_volume = to_number(
    prices.get("volume", pd.Series(index=prices.index, dtype="object"))
)


# Identify current-feed instruments
current_feed = (
    prices["price_source"] == "Current trade feed"
)

st.write(
    "Current feed with trades:",
    ((current_feed) & (trade_count > 0)).sum()
)

st.write(
    "Current feed with positive trading value:",
    ((current_feed) & (trading_value > 0)).sum()
)

st.write(
    "Current feed with positive volume:",
    ((current_feed) & (trading_volume > 0)).sum()
)

st.write(
    "Fallback instruments with trades:",
    ((~current_feed) & (trade_count > 0)).sum()
)
st.write(
    "Price source distribution:",
    prices["price_source"].value_counts(
        dropna=False
    ).to_dict()
)

st.write(
    "Price source missing:",
    prices["price_source"].isna().sum()
)

st.write(
    "Total instruments:",
    len(prices)
)

st.write(
    "Mutual fund symbols:",
    prices[
        prices["symbol"].str.endswith("MF", na=False)
    ]["symbol"].tolist()
)
st.write("DSE available columns:", prices.columns.tolist())
valid = prices[prices["ltp"].notna()]

st.subheader("Market Overview")
st.write(f"**Market status reported:** {status or 'Unavailable'}")

if not prices.empty:

    st.metric("Instruments returned", len(prices))
    st.metric("Positive prices", len(valid))
    st.metric(
        "Price coverage",
        f"{len(valid) / len(prices) * 100:.1f}%"
    )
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

    show(st, "Last traded price", "ltp", ",.2f")
    show(st, "Price change", "change", ",.2f")
    show(st, "Volume", "volume", ",.0f")
    st.caption("Price source: " + row["price_source"])

    if st.checkbox("Check dated history for this company"):
        today = datetime.now(DHAKA).date()
        history, history_error, _ = fetch_slow(
            "get_historical_data",
            str(today - timedelta(days=400)), str(today), selected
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

            # Calculate technical indicators
            technical, technical_error = calculate_technical_indicators(
                history
            )

            st.subheader("Technical Analysis")

            if technical is None:
                st.warning(technical_error)

            else:
                latest = technical.iloc[-1] 
                signal_result = generate_technical_signal(technical)
                stock_score = calculate_stock_score(technical)

                if stock_score is not None:

                    st.subheader("Technical Stock Score")

                    col1, col2 = st.columns(2)

                    col1.metric(
                        "Technical Score",
                        f"{stock_score['score']} / 8"
                    )

                    col2.metric(
                        "Technical Rating",
                        stock_score["rating"]
                    )

                else:
                    st.warning(
                        "Insufficient historical data for stock scoring."
                    )
                st.subheader("Technical Signal Assessment")

                st.metric(
                    "Technical Signal",
                    signal_result["Signal"]
                )

                st.metric(
                    "Signal Score",
                    signal_result["Score"]
                )

                st.info(signal_result["Explanation"])

                col1, col2, col3 = st.columns(3)

                col1.metric(
                    "RSI (14)",
                    f"{latest['RSI_14']:.2f}"
                    if pd.notna(latest["RSI_14"])
                    else "Unavailable"
                )

                col2.metric(
                    "SMA (20)",
                    f"{latest['SMA_20']:.2f}"
                    if pd.notna(latest["SMA_20"])
                    else "Unavailable"
                )

                col3.metric(
                    "SMA (50)",
                    f"{latest['SMA_50']:.2f}"
                    if pd.notna(latest["SMA_50"])
                    else "Unavailable"
                )


                st.write("Latest technical indicators")

                st.dataframe(
                    technical[
                        [
                            "date",
                            "close",
                            "SMA_20",
                            "SMA_50",
                            "EMA_20",
                            "EMA_50",
                            "RSI_14",
                            "MACD",
                            "MACD_Signal",
                            "MACD_Histogram"
                        ]
                    ].tail(10),
                    use_container_width=True,
                    hide_index=True
                )

                # Technical price chart
                st.subheader("Historical Price & Moving Averages")

                chart_data = technical.dropna(
                    subset=["date", "close"]
                ).copy()

                if not chart_data.empty:

                    price_chart = px.line(
                        chart_data,
                        x="date",
                        y=[
                            "close",
                            "SMA_20",
                            "SMA_50",
                            "EMA_20",
                            "EMA_50"
                        ],
                        title=f"{selected} - Price Trend Analysis"
                    )

                    st.plotly_chart(
                        price_chart,
                        use_container_width=True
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

st.subheader("🏆 DSE Technical Stock Ranking")

ranking_limit = st.selectbox(
    "Number of top-ranked stocks to display",
    [5, 10, 20],
    index=1
)

analysis_universe_limit = st.selectbox(
    "Number of stocks to analyse",
    [20, 50, 100],
    index=1
)




if st.button("Run DSE Stock Ranking"):

    if prices.empty:
        st.warning("No DSE price data available.")

    else:

        # Step 1: Prepare eligible instruments

        candidates = prices.copy()

        candidates["ranking_trades"] = to_number(
            candidates.get(
                "trade",
                pd.Series(index=candidates.index, dtype="object")
            )
        )

        candidates["ranking_value"] = to_number(
            candidates.get(
                "value",
                pd.Series(index=candidates.index, dtype="object")
            )
        )

        candidates["ranking_volume"] = to_number(
            candidates.get(
                "volume",
                pd.Series(index=candidates.index, dtype="object")
            )
        )

        candidates = candidates[
            candidates["ltp"].notna()
            & candidates["price_source"].eq("Current trade feed")
            & (candidates["ranking_trades"] > 0)
        ].copy()

        # Step 2: Exclude mutual funds

        candidates = candidates[
            ~candidates["symbol"].str.endswith(
                "MF", na=False
            )
        ].copy()

        # Step 3: Display eligible stocks

        st.write(
            "Eligible active stocks:",
            len(candidates)
        )

        st.write(
            "Eligible stock symbols:",
            candidates["symbol"].tolist()
        )

        # Step 4: Select activity measure

        ranking_method = "Alphabetical (activity unavailable)"

        candidates["ranking_activity"] = pd.NA

        if (candidates["ranking_value"] > 0).any():

            candidates["ranking_activity"] = (
                candidates["ranking_value"]
            )

            ranking_method = "Trading Value"

        elif (candidates["ranking_volume"] > 0).any():

            candidates["ranking_activity"] = (
                candidates["ranking_volume"]
            )

            ranking_method = "Trading Volume"

        # Step 5: Sort eligible stocks

        if ranking_method != "Alphabetical (activity unavailable)":

            candidates = candidates.sort_values(
                ["ranking_activity", "symbol"],
                ascending=[False, True],
                na_position="last"
            )

        else:

            candidates = candidates.sort_values("symbol")

        # Step 6: Select stocks for analysis

        selected_symbols = (
            candidates["symbol"]
            .dropna()
            .drop_duplicates()
            .head(analysis_universe_limit)
            .tolist()
        )

        st.write(
            "Stocks selected for technical analysis:",
            len(selected_symbols)
        )

        st.write(
            "Ranking limit:",
            ranking_limit
        )

        st.info(
            f"Eligible instruments: {len(candidates)} | "
            f"Analysis universe: {len(selected_symbols)} | "
            f"Final display: Top {ranking_limit} | "
            f"Selection method: {ranking_method}"
        )

        if len(selected_symbols) == 0:

            st.warning("No eligible equity stocks available.")

        else:

            ranking_results = []
            diagnostics = {
                "No historical data": 0,
                "Date column missing": 0,
                "Invalid dates": 0,
                "Stale historical data": 0,
                "Future dates": 0,
                "Insufficient technical data": 0,
                "Successful analysis": 0
            }
            progress = st.progress(0)
            freshness_excluded = 0
            future_excluded = 0
            missing_date_excluded = 0
            freshness_warnings = 0
            status_text = st.empty()

            
            # Step 7: Analyse historical data

            for i, symbol in enumerate(selected_symbols):

                candidate_row = candidates[
                    candidates["symbol"] == symbol
                ].iloc[0]

                status_text.write(
                    f"Analysing {symbol} "
                    f"({i + 1}/{len(selected_symbols)})"
                )

                today = datetime.now(DHAKA).date()

                history, history_error, retrieved = fetch_slow(
                    "get_historical_data",
                    str(today - timedelta(days=400)),
                    str(today),
                    symbol
                )

                # Step 7A: Validate historical data

                if history is None or history.empty:
                    diagnostics["No historical data"] += 1
                    progress.progress(
                        (i + 1) / len(selected_symbols)
                    )
                    continue

                history = history.copy()

                # Identify historical date column
                date_candidates = [
                    col for col in history.columns
                    if str(col).strip().lower() in [
                        "date", "datetime", "trading_date"
                    ]
                ]

                if not date_candidates:
                    history = history.reset_index()

                    date_candidates = [
                        col for col in history.columns
                        if str(col).strip().lower() in [
                            "date", "datetime", "trading_date"
                        ]
                    ]

                if not date_candidates:
                    diagnostics["Date column missing"] += 1
                    missing_date_excluded += 1

                    progress.progress(
                        (i + 1) / len(selected_symbols)
                    )
                    continue

                history = history.rename(
                    columns={
                        date_candidates[0]: "date"
                    }
                )

                # Step 7A-1: Validate historical freshness

                eligible, latest_date, age_days, freshness_status = (
                    validate_history_freshness(history)
                )

                if not eligible:

                    if latest_date is None:
                        diagnostics["Invalid dates"] += 1

                    elif age_days is not None and age_days < 0:
                        diagnostics["Future dates"] += 1
                        future_excluded += 1

                    else:
                        diagnostics["Stale historical data"] += 1
                        freshness_excluded += 1

                    progress.progress(
                        (i + 1) / len(selected_symbols)
                    )
                    continue

                if age_days >= 4:
                    freshness_warnings += 1

                # Step 7B: Calculate technical indicators

                technical, technical_error = (
                    calculate_technical_indicators(history)
                )

                if technical_error is not None:
                    diagnostics["Insufficient technical data"] += 1

                    progress.progress(
                        (i + 1) / len(selected_symbols)
                    )
                    continue

                if technical is None or technical.empty:
                    diagnostics["Insufficient technical data"] += 1

                    progress.progress(
                        (i + 1) / len(selected_symbols)
                    )
                    continue

                # Step 7C: Calculate stock score

                result = calculate_stock_score(technical)

                if result is None:
                    diagnostics["Insufficient technical data"] += 1

                    progress.progress(
                        (i + 1) / len(selected_symbols)
                    )
                    continue

                latest = technical.iloc[-1]

                # Step 7D: Save ranking result

                ranking_results.append({

                    "Symbol": symbol,
                    "Score": result["score"],
                    "Rating": result["rating"],

                    "Latest History Date": latest_date,
                    "History Age (Days)": age_days,
                    "Freshness Status": freshness_status,

                    # Individual technical scores
                    "RSI Score": result["rsi_score"],
                    "MACD Score": result["macd_score"],
                    "SMA Score": result["sma_score"],
                    "EMA Score": result["ema_score"],

                    # Technical indicators
                    "RSI": round(latest["RSI_14"], 2),
                    "MACD": round(latest["MACD"], 2),
                    "SMA_20": round(latest["SMA_20"], 2),
                    "SMA_50": round(latest["SMA_50"], 2),
                    "EMA_20": round(latest["EMA_20"], 2),
                    "EMA_50": round(latest["EMA_50"], 2),

                    # Liquidity information
                    "Trading Value": candidate_row["ranking_value"],
                    "Volume": candidate_row["ranking_volume"],
                    "Trades": candidate_row["ranking_trades"]
                })

                diagnostics["Successful analysis"] += 1

                progress.progress(
                    (i + 1) / len(selected_symbols)
                )

            status_text.success(
                "Ranking analysis completed."
            )
        st.subheader("Historical Data Diagnostics")

        st.write("Analysis diagnostics:", diagnostics)

        col1, col2, col3, col4 = st.columns(4)

        col1.metric("Successful Analysis", diagnostics["Successful analysis"])

        col2.metric("No Historical Data", diagnostics["No historical data"])

        col3.metric("Freshness Excluded", freshness_excluded)

        col4.metric("Future-Dated Excluded", future_excluded)

        st.write("Freshness warnings:", freshness_warnings)
        st.write("Missing date columns:", missing_date_excluded)

            # Step 8: Display ranking results

        if ranking_results:

                ranking_df = pd.DataFrame(ranking_results)

                ranking_df = ranking_df.sort_values(
                    ["Score", "Trading Value", "Symbol"],
                    ascending=[False, False, True]
                ).reset_index(drop=True)

                ranking_df.insert(
                    0,
                    "Rank",
                    range(1, len(ranking_df) + 1)
                )

                st.subheader("DSE Technical Ranking Results")

                st.write(
    "Stocks successfully analysed:",
    len(ranking_df)
)

                st.write(
                    "Stocks with insufficient historical data:",
                    len(selected_symbols) - len(ranking_df)
                    )

                st.subheader(
                    f"Top {ranking_limit} DSE Technical Stocks"
                    )

                st.dataframe(
                    ranking_df.head(ranking_limit),
                    use_container_width=True,
                    hide_index=True
                    )

                with st.expander("View complete technical ranking"):
                    st.dataframe(
                        ranking_df,
                        use_container_width=True,
                        hide_index=True
                    )

                st.caption(
                    "Ranking is based on technical scores. "
                    "Trading value is used as a secondary sorting factor."
                )

        else:

                st.warning(
                    "No stocks had sufficient historical data for ranking."
                )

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

report = validate_prices(prices)

comparison = compare_price_feeds(main, backup)

matching = int(comparison["match"].eq(True).sum())

different = int(comparison["match"].eq(False).sum())

not_comparable = int(comparison["match"].isna().sum())

col1, col2, col3 = st.columns(3)

col1.metric("Matching Prices", matching)

col2.metric("Different Prices", different)

col3.metric("Not Comparable", not_comparable)

st.write("### Price Comparison Details")

st.dataframe(
    comparison,
    use_container_width=True,
    hide_index=True
)

st.write("### Shares with Different Prices")

different_prices = comparison[
    comparison["match"] == False
].copy()
st.write("### First 15 Price Differences")

st.dataframe(
    different_prices[
        [
            "symbol",
            "ltp_main",
            "ltp_backup",
            "price_difference"
        ]
    ].head(15),
    use_container_width=True,
    hide_index=True
)
st.dataframe(
    different_prices,
    use_container_width=True,
    hide_index=True
)

col1, col2, col3 = st.columns(3)

col1.metric(
    "Total Instruments",
    report["Total instruments"]
)

col2.metric(
    "Valid Prices",
    report["Valid prices"]
)

col3.metric(
    "Missing Prices",
    report["Missing prices"]
)

st.write("### Feed Distribution")

st.write(report)

st.write("### Price Coverage")

st.progress(
    report["Price coverage (%)"] / 100
)

st.caption(
    "Price coverage measures availability, "
    "not accuracy or freshness."
)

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
