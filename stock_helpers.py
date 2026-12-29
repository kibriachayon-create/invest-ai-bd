import json
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st


def to_num(series):
    if isinstance(series, pd.Series):
        return pd.to_numeric(
            series.astype(str).str.replace(",", "", regex=False).str.replace("%", "", regex=False),
            errors="coerce",
        )
    return pd.to_numeric(pd.Series(series), errors="coerce")


def _flatten_dict(d, prefix=""):
    out = {}
    if not isinstance(d, dict):
        return out
    for k, v in d.items():
        key = f"{prefix} {k}".strip() if prefix else str(k)
        if isinstance(v, dict):
            out.update(_flatten_dict(v, key))
        elif isinstance(v, list):
            if v and isinstance(v[0], (dict, list)):
                continue
            out[key] = ", ".join(str(x) for x in v[:10])
        else:
            if v is not None and str(v).strip() != "":
                out[key] = v
    return out


def extract_profile(details):
    if details is None:
        return {}
    if isinstance(details, pd.DataFrame):
        if details.empty:
            return {}
        row = details.iloc[0].to_dict()
        return {
            "company_name": str(
                row.get("company_name", row.get("company", row.get("name", ""))) or ""
            ).strip(),
            "raw": row,
        }
    if isinstance(details, dict):
        flat = _flatten_dict(details)
        name = ""
        for k, v in flat.items():
            kl = k.lower()
            if any(t in kl for t in ("company name", "company_name", "name of company", "security name")):
                name = str(v).strip()
                break
        return {"company_name": name, "raw": details, "flat": flat}
    return {"company_name": "", "raw": details, "flat": {}}


def render_fundamentals(details, pe_df, symbol, history):
    profile = extract_profile(details)
    flat = profile.get("flat") or _flatten_dict(details)

    if pe_df is not None and not pe_df.empty:
        cols = [c for c in pe_df.columns if "symbol" in c.lower() or "code" in c.lower()]
        if cols:
            sc = cols[0]
            hit = pe_df[pe_df[sc].astype(str).str.upper().str.strip().eq(symbol.upper())]
            if not hit.empty:
                for k, v in hit.iloc[0].items():
                    flat[f"P/E {k}"] = v

    if not flat:
        st.info("No fundamental fields returned by provider.")
        return

    df = pd.DataFrame(
        [{"Field": str(k), "Value": str(v)} for k, v in flat.items()]
    )
    st.dataframe(df, use_container_width=True, hide_index=True)


def render_candlestick(symbol, technical):
    if technical is None or technical.empty:
        st.info("No chart data.")
        return

    df = technical.tail(180)
    fig = go.Figure()
    if {"high", "low", "open", "close"}.issubset(df.columns):
        fig.add_trace(
            go.Candlestick(
                x=df["date"],
                open=df["open"],
                high=df["high"],
                low=df["low"],
                close=df["close"],
                name=symbol,
            )
        )
    else:
        fig.add_trace(
            go.Scatter(
                x=df["date"],
                y=df["close"],
                mode="lines",
                name=symbol,
            )
        )

    if "SMA20" in df.columns:
        fig.add_trace(
            go.Scatter(x=df["date"], y=df["SMA20"], mode="lines", name="SMA20")
        )
    if "SMA50" in df.columns:
        fig.add_trace(
            go.Scatter(x=df["date"], y=df["SMA50"], mode="lines", name="SMA50")
        )

    fig.update_layout(
        title=f"{symbol} Price Chart",
        paper_bgcolor="#0b0f19",
        plot_bgcolor="#0b0f19",
        font=dict(color="#e6edf3"),
        height=460,
        margin=dict(l=40, r=20, t=50, b=40),
    )
    st.plotly_chart(fig, use_container_width=True)


def render_price_table(history, last_n=90):
    if history is None or history.empty:
        return
    cols = [c for c in ["date", "open", "high", "low", "close", "volume"] if c in history.columns]
    st.markdown("##### Historical price table")
    st.dataframe(
        history[cols].tail(last_n).sort_values("date", ascending=False),
        use_container_width=True,
        hide_index=True,
    )


def render_seasonality(history):
    if history is None or history.empty or "date" not in history.columns:
        return
    df = history.copy()
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["date"])
    if df.empty:
        return
    df["Month"] = df["date"].dt.strftime("%Y-%m")
    monthly = (
        df.set_index("date")["close"]
        .resample("ME")
        .last()
        .dropna()
    )
    if monthly.empty:
        return
    st.markdown("##### Monthly close trend")
    st.line_chart(monthly, height=220)


def render_shareholding(details):
    if details is None:
        st.info("No shareholding details returned.")
        return
    tables = []
    if isinstance(details, pd.DataFrame):
        tables.append(details)
    elif isinstance(details, dict):
        for k, v in details.items():
            if isinstance(v, pd.DataFrame) and not v.empty and any(
                t in str(k).lower() for t in ("share", "holding", "owner")
            ):
                tables.append(v)
            elif isinstance(v, list) and v and isinstance(v[0], dict) and any(
                t in str(k).lower() for t in ("share", "holding", "owner")
            ):
                tables.append(pd.DataFrame(v))
    if not tables:
        st.info("No tabular shareholding section returned by provider.")
        return
    for i, t in enumerate(tables):
        st.markdown(f"##### Shareholding table {i + 1}")
        st.dataframe(t, use_container_width=True, hide_index=True)


def render_news_cards(news_df, symbol):
    if news_df is None or news_df.empty:
        st.info("No news returned by provider.")
        return
    st.dataframe(news_df.head(30), use_container_width=True, hide_index=True)


def render_profile(details):
    if details is None:
        return
    flat = _flatten_dict(details)
    if not flat:
        st.info("No profile details.")
        return
    for k, v in list(flat.items())[:60]:
        st.write(f"**{k}:** {v}")
