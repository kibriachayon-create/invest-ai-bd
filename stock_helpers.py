# stock_helpers.py
import math
import re

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import requests
import streamlit as st


# ============================================================
# Basic helpers
# ============================================================

def to_num(v):
    if v is None:
        return np.nan
    if isinstance(v, (int, float, np.number)):
        try:
            return float(v)
        except Exception:
            return np.nan
    s = str(v).strip().replace(",", "").replace("%", "")
    if s in ("", "-", "—", "--", "N/A", "n/a", "None", "nan", "NaN"):
        return np.nan
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    m = re.search(r"-?\d+(?:\.\d+)?", s)
    if not m:
        return np.nan
    val = float(m.group(0))
    return -val if neg else val


def fmt(v, suffix=""):
    if v is None:
        return "—"
    if isinstance(v, (float, np.floating)) and math.isnan(float(v)):
        return "—"
    if isinstance(v, (int, float, np.number)):
        return f"{float(v):,.2f}{suffix}"
    return f"{v}{suffix}"


def _clean_value(v):
    if v is None:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    if isinstance(v, str) and v.strip().lower() in ("", "nan", "none", "-", "n/a"):
        return None
    return v


def iter_detail_tables(value, prefix="Company data"):
    if isinstance(value, pd.DataFrame):
        if not value.empty:
            yield prefix, value.copy()
    elif isinstance(value, dict):
        for key, child in value.items():
            yield from iter_detail_tables(
                child, f"{prefix} · {str(key).replace('_', ' ').title()}"
            )
    elif isinstance(value, (list, tuple)) and value:
        try:
            frame = pd.DataFrame(value)
            if not frame.empty:
                yield prefix, frame
        except Exception:
            return


def _flatten_all(obj, prefix=""):
    out = {}
    if isinstance(obj, pd.DataFrame):
        if not obj.empty:
            cols = {str(c).lower(): c for c in obj.columns}
            field_col = next(
                (cols[c] for c in cols if any(x in c for x in ("field", "particular", "description", "metric", "item"))),
                None,
            )
            val_col = next(
                (cols[c] for c in cols if any(x in c for x in ("value", "amount", "figure", "data"))),
                None,
            )
            if field_col and val_col:
                for _, row in obj.iterrows():
                    f = str(row[field_col]).strip()
                    if f and f.lower() != "nan":
                        out[f] = row[val_col]
            elif len(obj) == 1:
                for c in obj.columns:
                    out[f"{prefix} {c}".strip()] = obj.iloc[0][c]
        return out
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.update(_flatten_all(v, f"{prefix} {k}".strip()))
    elif isinstance(obj, (list, tuple)):
        for i, item in enumerate(obj):
            out.update(_flatten_all(item, f"{prefix} {i}".strip()))
    else:
        out[prefix] = obj
    return out


def scan_tables_for_fields(details):
    out = {}
    for _name, frame in iter_detail_tables(details):
        if frame.empty:
            continue
        cols = {str(c).lower(): c for c in frame.columns}
        field_col = next(
            (cols[c] for c in cols if any(x in c for x in ("field", "particular", "description", "metric", "item"))),
            None,
        )
        val_col = next(
            (cols[c] for c in cols if any(x in c for x in ("value", "amount", "figure", "data"))),
            None,
        )
        if field_col and val_col:
            for _, row in frame.iterrows():
                f = str(row[field_col]).strip()
                if f and f.lower() != "nan":
                    out[f] = row[val_col]
    return out


def all_fields(details):
    return {**_flatten_all(details), **scan_tables_for_fields(details)}


def field_map(fields):
    out = {}
    for k, v in fields.items():
        nk = re.sub(r"[^a-z0-9]+", " ", str(k).lower()).strip()
        vv = _clean_value(v)
        if nk and vv is not None:
            out[nk] = vv
    return out


def _pick(norm, tokens, exclude=()):
    for k, v in norm.items():
        if any(t in k for t in tokens) and not any(e in k for e in exclude):
            vv = _clean_value(v)
            if vv is not None:
                return vv
    return None


def find_value_by_tokens(obj, tokens, max_depth=5):
    if max_depth < 0 or obj is None:
        return None
    if isinstance(obj, dict):
        for k, v in obj.items():
            name = str(k).lower().replace("_", " ")
            if any(t in name for t in tokens) and not isinstance(v, (dict, list, tuple, pd.DataFrame)):
                vv = _clean_value(v)
                if vv is not None:
                    return vv
        for v in obj.values():
            res = find_value_by_tokens(v, tokens, max_depth - 1)
            if res is not None:
                return res
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            res = find_value_by_tokens(item, tokens, max_depth - 1)
            if res is not None:
                return res
    return None


# ============================================================
# StockNow-style profile, fundamentals, shareholding, charts
# ============================================================

def extract_profile(details):
    norm = field_map(all_fields(details))
    return {
        "company_name": _pick(norm, ["company name", "name of company", "security name", "name of the company"]) or "",
        "sector": _pick(norm, ["sector"]) or "",
        "category": _pick(norm, ["category"]) or "",
        "paid_up": _pick(norm, ["paid up", "paidup"]) or "",
        "market_cap": _pick(norm, ["market cap", "marketcap"]) or "",
        "authorized_cap": _pick(norm, ["authorized cap", "authorised cap", "authorized capital"]) or "",
        "long_term_loan": _pick(norm, ["long term loan", "long term borrowing"]) or "",
        "short_term_loan": _pick(norm, ["short term loan", "short term borrowing"]) or "",
        "reserve_surplus": _pick(norm, ["reserve", "surplus"]) or "",
        "operational_status": _pick(norm, ["operational status", "status"]) or "",
        "listing_year": _pick(norm, ["listing year", "listed year", "year of listing"]) or "",
        "office_address": _pick(norm, ["office address", "head office", "address"]) or "",
        "phone": _pick(norm, ["phone", "telephone", "contact"]) or "",
        "email": _pick(norm, ["email", "e-mail"]) or "",
        "fax": _pick(norm, ["fax"]) or "",
        "website": _pick(norm, ["website", "web"]) or "",
    }


def extract_key_metrics(details, pe_norm=None, symbol="", history=None):
    norm = field_map(all_fields(details))
    m = {}

    m["EPS (TTM)"] = _pick(norm, ["eps ttm", "eps (ttm)"]) or _pick(norm, ["eps"])
    m["NAV"] = _pick(norm, ["nav", "net asset value"])
    m["P/E (TTM)"] = _pick(norm, ["pe ttm", "p/e ttm", "pe", "p/e"])
    m["Total Shares"] = _pick(norm, ["ttl share", "total share", "total no of securities", "outstanding"])
    m["Year End"] = _pick(norm, ["yr end", "year end"])
    m["EPS Ann"] = _pick(norm, ["eps ann", "annual eps"])
    m["EPS Q1"] = _pick(norm, ["eps q1"])
    m["EPS Q2"] = _pick(norm, ["eps q2"])
    m["EPS Q3"] = _pick(norm, ["eps q3"])
    m["NOCFPS"] = _pick(norm, ["nocfps"])
    m["Dividend"] = _pick(norm, ["div", "dividend"])
    m["Dividend Yield"] = _pick(norm, ["div yield", "dividend yield", "yield"])
    m["52W High"] = _pick(norm, ["52w h", "52 week high", "52w high"])
    m["52W Low"] = _pick(norm, ["52w l", "52 week low", "52w low"])
    m["Paid-up"] = _pick(norm, ["paid up", "paidup"])
    m["Market Cap"] = _pick(norm, ["market cap", "marketcap"])
    m["Authorized Cap"] = _pick(norm, ["authorized cap", "authorised cap"])
    m["Reserve & Surp"] = _pick(norm, ["reserve", "surplus"])
    m["Listing Year"] = _pick(norm, ["listing year", "listed year"])

    if isinstance(pe_norm, pd.DataFrame) and not pe_norm.empty:
        code_col = next((c for c in ["symbol", "trading_code", "code"] if c in pe_norm.columns), None)
        if code_col and symbol:
            match = pe_norm[pe_norm[code_col].astype(str).str.upper().eq(str(symbol).upper())]
            if not match.empty:
                row = match.iloc[-1]
                for col in pe_norm.columns:
                    cl = str(col).lower()
                    if "pe" in cl and "eps" not in cl:
                        v = to_num(row[col])
                        if not pd.isna(v):
                            m["P/E (TTM)"] = v
                    elif "eps" in cl:
                        v = to_num(row[col])
                        if not pd.isna(v):
                            m["EPS (TTM)"] = v

    if isinstance(history, pd.DataFrame) and not history.empty and "close" in history.columns:
        close = pd.to_numeric(history["close"], errors="coerce").dropna()
        if not close.empty:
            if pd.isna(m.get("52W High")):
                m["52W High"] = float(close.tail(252).max())
            if pd.isna(m.get("52W Low")):
                m["52W Low"] = float(close.tail(252).min())

    clean = {}
    for k, v in m.items():
        if v is None:
            continue
        if isinstance(v, (float, np.floating)) and pd.isna(v):
            continue
        if str(v).strip().lower() in ("", "none", "nan", "-"):
            continue
        clean[k] = v
    return clean


def render_profile(details):
    p = extract_profile(details)
    rows = [
        ("Sector", p["sector"]),
        ("Category", p["category"]),
        ("Paid-up", p["paid_up"]),
        ("Market Cap", p["market_cap"]),
        ("Authorized Cap", p["authorized_cap"]),
        ("Long term loan", p["long_term_loan"]),
        ("Short term loan", p["short_term_loan"]),
        ("Reserve & Surp", p["reserve_surplus"]),
        ("Operational Status", p["operational_status"]),
        ("Listing Year", p["listing_year"]),
    ]
    rows = [(k, v) for k, v in rows if v not in (None, "", "nan", "None")]
    if rows:
        st.markdown("##### Company Profile")
        st.dataframe(
            pd.DataFrame(rows, columns=["Field", "Value"]),
            use_container_width=True,
            hide_index=True,
        )

    addr = [
        ("Office Address", p["office_address"]),
        ("Phone", p["phone"]),
        ("Email", p["email"]),
        ("Fax", p["fax"]),
        ("Website", p["website"]),
    ]
    addr = [(k, v) for k, v in addr if v not in (None, "", "nan", "None")]
    if addr:
        st.markdown("##### Address & Contact")
        st.dataframe(
            pd.DataFrame(addr, columns=["Field", "Value"]),
            use_container_width=True,
            hide_index=True,
        )


def render_fundamentals(details, pe_norm=None, selected_symbol="", history=None):
    st.markdown("##### Fundamentals & Key Metrics")
    metrics = extract_key_metrics(details, pe_norm, selected_symbol, history)

    if metrics:
        top_keys = ["EPS (TTM)", "NAV", "P/E (TTM)", "Dividend Yield", "52W High", "52W Low"]
        shown = [(k, metrics[k]) for k in top_keys if k in metrics]
        if shown:
            cols = st.columns(len(shown))
            for col, (k, v) in zip(cols, shown):
                num = to_num(v)
                col.metric(k, fmt(num) if not pd.isna(num) else str(v))

        df = pd.DataFrame(
            [{"Metric": k, "Value": v} for k, v in metrics.items()]
        )
        st.dataframe(df, use_container_width=True, hide_index=True)
    else:
        st.caption("No standard fundamental metrics found in provider response.")

    render_profile(details)


def render_shareholding(details):
    try:
        from ownership import find_shareholding_changes
    except Exception:
        find_shareholding_changes = None

    res = find_shareholding_changes(details) if find_shareholding_changes else None
    if not res:
        st.info("No multi-period shareholding table returned for this company.")
        return

    st.markdown("##### Shareholding Breakdown")
    latest_dt = res.get("latest_date")
    prev_dt = res.get("prev_date")
    if hasattr(latest_dt, "date"):
        latest_dt = latest_dt.date()
    if hasattr(prev_dt, "date"):
        prev_dt = prev_dt.date()
    st.caption(f"Latest: {latest_dt} vs Previous: {prev_dt}")

    cat_order = [
        ("director", "Director"),
        ("govt", "Govt"),
        ("institute", "Institute"),
        ("foreign", "Foreign"),
        ("public", "Public"),
    ]
    cols = st.columns(5)
    for col, (key, label) in zip(cols, cat_order):
        val = res["latest_values"].get(key)
        ch = res["changes"].get(key)
        if val is None:
            col.metric(label, "—")
        else:
            delta_txt = None
            if ch is not None:
                arrow = "▲" if ch > 0 else ("▼" if ch < 0 else "•")
                delta_txt = f"{arrow} {ch:+.2f}%"
            col.metric(label, f"{val:.2f}%", delta_txt)

    rows = []
    for key, label in cat_order:
        ch_val = res["changes"].get(key)
        if ch_val is None:
            pos_label = "—"
        elif ch_val > 0:
            pos_label = "Positive"
        elif ch_val < 0:
            pos_label = "Negative"
        else:
            pos_label = "Unchanged"
        rows.append({
            "Category": label,
            "Latest %": res["latest_values"].get(key),
            "Change %": ch_val,
            "Signal": pos_label,
        })
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
    st.caption(
        "Positive changes in Director, Govt, Institute and Foreign holdings are treated as positive research signals; "
        "this is not a buy/sell instruction."
    )


def render_candlestick(selected_symbol, selected_history):
    df = selected_history.copy()
    required = ["date", "open", "high", "low", "close"]
    has_ohlc = all(c in df.columns for c in required)
    if has_ohlc:
        df = df.dropna(subset=required).copy()

    if has_ohlc and not df.empty:
        fig = go.Figure()
        fig.add_trace(
            go.Candlestick(
                x=df["date"],
                open=df["open"],
                high=df["high"],
                low=df["low"],
                close=df["close"],
                name=f"{selected_symbol} OHLC",
                increasing_line_color="#16c784",
                decreasing_line_color="#ea3943",
            )
        )
        for ma_col, color in [("SMA20", "#60a5fa"), ("SMA50", "#f59e0b")]:
            if ma_col in df.columns and df[ma_col].notna().any():
                fig.add_trace(
                    go.Scatter(
                        x=df["date"],
                        y=df[ma_col],
                        name=ma_col,
                        line=dict(width=1.4, color=color),
                    )
                )
        if "volume" in df.columns and df["volume"].notna().any():
            fig.add_trace(
                go.Bar(
                    x=df["date"],
                    y=df["volume"],
                    name="Volume",
                    yaxis="y2",
                    marker_color="rgba(96,165,250,0.35)",
                )
            )
        fig.update_layout(
            title=f"{selected_symbol} · Candlestick & Volume",
            xaxis_title="Date",
            yaxis_title="Price (BDT)",
            yaxis2=dict(title="Volume", overlaying="y", side="right", showgrid=False),
            xaxis_rangeslider_visible=False,
            paper_bgcolor="#000000",
            plot_bgcolor="#000000",
            font=dict(color="#e5e7eb"),
            height=430,
            margin=dict(l=12, r=12, t=55, b=12),
        )
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("Open/High/Low columns were not returned; showing Close & Volume fallback.")
        if "date" in df.columns and "close" in df.columns:
            fallback = go.Figure()
            fallback.add_trace(
                go.Scatter(
                    x=df["date"],
                    y=df["close"],
                    name="Close",
                    line=dict(color="#16c784", width=2.2),
                )
            )
            if "volume" in df.columns and df["volume"].notna().any():
                fallback.add_trace(
                    go.Bar(
                        x=df["date"],
                        y=df["volume"],
                        name="Volume",
                        yaxis="y2",
                        opacity=0.35,
                    )
                )
            fallback.update_layout(
                title=f"{selected_symbol} · Close & Volume",
                xaxis_title="Date",
                yaxis_title="Price (BDT)",
                yaxis2=dict(title="Volume", overlaying="y", side="right", showgrid=False),
                paper_bgcolor="#000000",
                plot_bgcolor="#000000",
                font=dict(color="#e5e7eb"),
                height=420,
            )
            st.plotly_chart(fallback, use_container_width=True)


def render_price_table(history, last_n=90):
    if not isinstance(history, pd.DataFrame) or history.empty or "date" not in history.columns:
        return
    df = history.copy().sort_values("date")
    if "close" in df.columns:
        df["close"] = pd.to_numeric(df["close"], errors="coerce")
        df["change"] = df["close"].diff()
        df["change_pct"] = df["close"].pct_change() * 100
    tail = df.tail(last_n).copy().sort_values("date", ascending=False)

    st.markdown(f"##### Price Table (Last {last_n} working days)")
    if "close" in df.columns:
        avg_p = df["close"].tail(last_n).mean()
        max_p = df["close"].tail(last_n).max()
        min_p = df["close"].tail(last_n).min()
        c1, c2, c3 = st.columns(3)
        c1.metric("Avg Price", fmt(avg_p))
        c2.metric("Max Price", fmt(max_p))
        c3.metric("Min Price", fmt(min_p))

    show_cols = []
    rename = {
        "date": "Date",
        "close": "Closing",
        "volume": "Volume",
        "change": "Change",
        "change_pct": "Ch(%)",
        "value": "Value",
        "trade": "Trade",
        "open": "Open",
        "high": "High",
        "low": "Low",
    }
    for c in ["date", "close", "volume", "change", "change_pct", "value", "trade", "open", "high", "low"]:
        if c in tail.columns:
            show_cols.append(c)
    if show_cols:
        view = tail[show_cols].rename(columns=rename)
        st.dataframe(view, use_container_width=True, hide_index=True)


def render_seasonality(history):
    if not isinstance(history, pd.DataFrame) or history.empty or "date" not in history.columns or "close" not in history.columns:
        return
    df = history[["date", "close"]].dropna().copy()
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["date"]).sort_values("date")
    if len(df) < 40:
        return
    df["year"] = df["date"].dt.year
    df["month"] = df["date"].dt.month

    years = sorted(df["year"].unique())[-4:]
    df = df[df["year"].isin(years)]
    records = []
    for y, grp in df.groupby("year"):
        grp = grp.sort_values("date")
        start_close = grp["close"].iloc[0]
        if not start_close or start_close <= 0:
            continue
        monthly = grp.groupby("month")["close"].last()
        for m in range(1, 13):
            if m in monthly.index:
                val = (monthly.loc[m] / start_close - 1) * 100
                records.append({"Year": str(y), "Month": m, "Return %": val})
    if not records:
        return
    sdf = pd.DataFrame(records)
    fig = go.Figure()
    for y in sorted(sdf["Year"].unique()):
        sub = sdf[sdf["Year"] == y].sort_values("Month")
        fig.add_trace(go.Scatter(x=sub["Month"], y=sub["Return %"], mode="lines+markers", name=y))
    fig.update_layout(
        title="Price Seasonality (monthly return % by year)",
        xaxis=dict(
            tickmode="array",
            tickvals=list(range(1, 13)),
            ticktext=["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
        ),
        yaxis_title="Return %",
        height=340,
        paper_bgcolor="#000000",
        plot_bgcolor="#000000",
        font=dict(color="#e5e7eb"),
    )
    st.plotly_chart(fig, use_container_width=True)


def render_news_cards(news_df, symbol=""):
    if not isinstance(news_df, pd.DataFrame) or news_df.empty:
        st.info("No news items returned.")
        return
    df = news_df.copy()
    df.columns = [str(c).strip().lower().replace(" ", "_") for c in df.columns]
    title_col = next((c for c in ["title", "headline", "news", "description", "subject"] if c in df.columns), None)
    date_col = next((c for c in ["date", "published", "time", "datetime"] if c in df.columns), None)
    if title_col is None:
        st.dataframe(df.head(30), use_container_width=True, hide_index=True)
        return

    pos_words = ["profit", "growth", "dividend", "bonus", "increase", "rise", "up", "record", "approved", "elected"]
    neg_words = ["loss", "fall", "decline", "down", "penalty", "cut", "decrease", "drop", "negative"]

    for _, row in df.head(15).iterrows():
        title = str(row[title_col])
        dt = str(row[date_col]) if date_col and pd.notna(row[date_col]) else ""
        low = title.lower()
        pos = sum(1 for w in pos_words if w in low)
        neg = sum(1 for w in neg_words if w in low)
        if pos > neg:
            sentiment = "Positive"
            color = "#16c784"
        elif neg > pos:
            sentiment = "Negative"
            color = "#ea3943"
        else:
            sentiment = "Neutral"
            color = "#9ca3af"
        with st.container(border=True):
            st.markdown(f"**{title}**")
            st.caption(f"{symbol} · {dt} · Possible sentiment: <span style='color:{color}'>{sentiment}</span>", unsafe_allow_html=True)


# ============================================================
# StockNow-style Market Overview widgets
# ============================================================

def render_market_summary_strip(prices_df, market_info=None):
    """Top strip like StockNow: Trade, Volume, Value, Advanced/Declined/Unchanged + DSEX/DSES/DS30."""
    df = prices_df.copy()
    trade_sum = to_num(df["trade"]).sum() if "trade" in df.columns else np.nan
    value_sum = to_num(df["value"]).sum() if "value" in df.columns else np.nan
    vol_sum = to_num(df["volume"]).sum() if "volume" in df.columns else np.nan

    chg = to_num(df["change"]) if "change" in df.columns else pd.Series(dtype=float)
    adv = int((chg > 0).sum())
    dec = int((chg < 0).sum())
    unc = int((chg == 0).sum())
    total = max(adv + dec + unc, 1)
    adv_pct = adv / total * 100
    dec_pct = dec / total * 100
    unc_pct = unc / total * 100

    st.markdown("""
    <div style="display:flex;gap:12px;margin-bottom:10px;">
      <div style="flex:1;background:#0a0a0a;border:1px solid #222;border-radius:10px;padding:12px;text-align:center;">
        <div style="color:#60a5fa;font-size:12px;letter-spacing:0.06em;">TRADE</div>
        <div style="color:#fff;font-size:22px;font-weight:700;">{trade:,}</div>
      </div>
      <div style="flex:1;background:#0a0a0a;border:1px solid #222;border-radius:10px;padding:12px;text-align:center;">
        <div style="color:#f59e0b;font-size:12px;letter-spacing:0.06em;">VOLUME</div>
        <div style="color:#fff;font-size:22px;font-weight:700;">{vol_cr:.2f} Cr</div>
      </div>
      <div style="flex:1;background:#0a0a0a;border:1px solid #222;border-radius:10px;padding:12px;text-align:center;">
        <div style="color:#16c784;font-size:12px;letter-spacing:0.06em;">VALUE</div>
        <div style="color:#fff;font-size:22px;font-weight:700;">{val_cr:.2f} Cr</div>
      </div>
    </div>
    """.format(
        trade=int(trade_sum) if not pd.isna(trade_sum) else 0,
        vol_cr=float(vol_sum) / 1e7 if not pd.isna(vol_sum) else 0.0,
        val_cr=float(value_sum) / 1e7 if not pd.isna(value_sum) else 0.0,
    ), unsafe_allow_html=True)

    c1, c2, c3 = st.columns(3)
    c1.markdown(
        f"<div style='background:#062c1b;border:1px solid #14532d;border-radius:10px;padding:10px;text-align:center;color:#86efac;'>"
        f"<div style='font-size:12px;'>ADVANCED</div><div style='font-size:20px;font-weight:700;'>{adv} ({adv_pct:.0f}%)</div></div>",
        unsafe_allow_html=True,
    )
    c2.markdown(
        f"<div style='background:#3b0d0d;border:1px solid #7f1d1d;border-radius:10px;padding:10px;text-align:center;color:#fca5a5;'>"
        f"<div style='font-size:12px;'>DECLINED</div><div style='font-size:20px;font-weight:700;'>{dec} ({dec_pct:.0f}%)</div></div>",
        unsafe_allow_html=True,
    )
    c3.markdown(
        f"<div style='background:#1e1b4b;border:1px solid #3730a3;border-radius:10px;padding:10px;text-align:center;color:#c7d2fe;'>"
        f"<div style='font-size:12px;'>UNCHANGED</div><div style='font-size:20px;font-weight:700;'>{unc} ({unc_pct:.0f}%)</div></div>",
        unsafe_allow_html=True,
    )

    # Index row if market_info has columns
    mdf = market_info.copy() if isinstance(market_info, pd.DataFrame) and not market_info.empty else pd.DataFrame()
    if not mdf.empty:
        mdf.columns = [str(c).strip().lower().replace(" ", "_") for c in mdf.columns]
        last_row = mdf.iloc[-1]
        idx_items = []
        for label, token in [("DSEX", "dsex"), ("DSES", "dses"), ("DS30", "ds30")]:
            col = next((c for c in mdf.columns if token in c), None)
            if col:
                val = to_num(last_row[col])
                idx_items.append((label, val))
        if idx_items:
            idx_cols = st.columns(len(idx_items))
            for col, (label, val) in zip(idx_cols, idx_items):
                col.metric(label, f"{val:,.2f}" if not pd.isna(val) else "—")


def render_sector_heatmap(prices_df, sector_map=None):
    """
    StockNow-style treemap heatmap: grouped by sector, sized by traded value,
    colored by % change. Uses sector_map {symbol: sector} if available.
    """
    df = prices_df.copy()
    if df.empty:
        return
    if "change" not in df.columns or "symbol" not in df.columns:
        return

    df["change_num"] = to_num(df["change"])
    df["ltp_num"] = to_num(df["ltp"])
    df["ycp_num"] = to_num(df["ycp"]) if "ycp" in df.columns else np.nan
    df["value_num"] = to_num(df["value"]) if "value" in df.columns else np.nan

    # Change %: prefer explicit change / ycp
    if "ycp_num" in df.columns:
        df["change_pct"] = np.where(
            df["ycp_num"].notna() & (df["ycp_num"] > 0),
            df["change_num"] / df["ycp_num"] * 100,
            np.nan,
        )
    else:
        df["change_pct"] = np.nan

    # If change is already a percent or missing, fallback
    df["change_pct"] = df["change_pct"].fillna(df["change_num"])
    df["value_num"] = df["value_num"].fillna(0)

    sector_map = sector_map or {}
    df["Sector"] = df["symbol"].map(lambda s: sector_map.get(str(s).upper(), "Others"))
    df = df[df["value_num"] > 0].copy()
    if df.empty:
        return

    df["Label"] = df["symbol"].astype(str) + "<br>" + df["change_pct"].map(lambda x: f"{x:+.2f}%" if pd.notna(x) else "")
    df["AbsChange"] = df["change_pct"].abs()

    fig = px.treemap(
        df,
        path=["Sector", "Label"],
        values="value_num",
        color="change_pct",
        color_continuous_scale=[
            (0.0, "#ea3943"),
            (0.5, "#374151"),
            (1.0, "#16c784"),
        ],
        color_continuous_midpoint=0.0,
        hover_data={"symbol": True, "ltp_num": True, "change_pct": True, "value_num": True},
    )
    fig.update_layout(
        margin=dict(l=0, r=0, t=30, b=0),
        height=520,
        paper_bgcolor="#000000",
        plot_bgcolor="#000000",
        font=dict(color="#f3f4f6", size=11),
        title="Market Heatmap (Sector → Symbol, sized by value, red/green by % change)",
    )
    fig.update_traces(
        textfont=dict(size=11, color="#ffffff"),
        marker=dict(line=dict(width=1, color="#000000")),
    )
    st.plotly_chart(fig, use_container_width=True)


def render_sector_stacked_bars(prices_df, sector_map=None, category_map=None):
    """
    StockNow-style:
      1) Top Sectors By Gainer (Up / Down / Equal)
      2) Top Sectors By Value/Category (A / B / N / Z)
    """
    df = prices_df.copy()
    if df.empty or "symbol" not in df.columns:
        return
    df["symbol"] = df["symbol"].astype(str).str.upper()
    sector_map = sector_map or {}
    category_map = category_map or {}

    df["Sector"] = df["symbol"].map(lambda s: sector_map.get(s, "Others"))
    df["Category"] = df["symbol"].map(lambda s: category_map.get(s, "N"))

    df["change_num"] = to_num(df["change"]) if "change" in df.columns else 0.0
    df["value_num"] = to_num(df["value"]) if "value" in df.columns else 0.0
    df["ycp_num"] = to_num(df["ycp"]) if "ycp" in df.columns else np.nan

    df["change_pct"] = np.where(
        df["ycp_num"].notna() & (df["ycp_num"] > 0),
        df["change_num"] / df["ycp_num"] * 100,
        df["change_num"],
    )

    df["Dir"] = np.select(
        [df["change_pct"] > 0, df["change_pct"] < 0],
        ["Up", "Down"],
        default="Eql",
    )

    # ---- Chart 1: Top Sectors by Gainer ----
    g = (
        df.groupby(["Sector", "Dir"])
        .size()
        .reset_index(name="Count")
    )
    sector_totals = g.groupby("Sector")["Count"].sum().sort_values(ascending=False).head(18).index
    g = g[g["Sector"].isin(sector_totals)]

    fig1 = px.bar(
        g,
        x="Sector",
        y="Count",
        color="Dir",
        barmode="stack",
        color_discrete_map={"Up": "#16c784", "Down": "#ea3943", "Eql": "#6366f1"},
        title="Top Sectors By Gainer",
        height=360,
    )
    fig1.update_layout(
        paper_bgcolor="#000000",
        plot_bgcolor="#000000",
        font=dict(color="#e5e7eb"),
        margin=dict(l=10, r=10, t=45, b=80),
        legend=dict(orientation="h", y=1.08, x=0),
    )
    fig1.update_xaxes(tickangle=-65)

    # ---- Chart 2: Top Sectors by Value / Category ----
    c = (
        df.groupby(["Sector", "Category"])
        .size()
        .reset_index(name="Count")
    )
    c = c[c["Sector"].isin(sector_totals)]

    fig2 = px.bar(
        c,
        x="Sector",
        y="Count",
        color="Category",
        barmode="stack",
        color_discrete_map={
            "A": "#16c784",
            "B": "#6366f1",
            "N": "#3b82f6",
            "Z": "#ea3943",
        },
        title="Top Sectors By Value/Category",
        height=360,
    )
    fig2.update_layout(
        paper_bgcolor="#000000",
        plot_bgcolor="#000000",
        font=dict(color="#e5e7eb"),
        margin=dict(l=10, r=10, t=45, b=80),
        legend=dict(orientation="h", y=1.08, x=0),
    )
    fig2.update_xaxes(tickangle=-65)

    col1, col2 = st.columns(2)
    with col1:
        st.plotly_chart(fig1, use_container_width=True)
    with col2:
        st.plotly_chart(fig2, use_container_width=True)


def render_circuit_halt_and_events(prices_df, news_df=None):
    """
    3-column StockNow-style row:
      - Circuit / Halt Shares (Upper & Lower limit derived from % change)
      - Upcoming Events (from news / announcements)
      - Block Transactions (large trades derived from current feed)
    """
    df = prices_df.copy()
    if not df.empty:
        df["symbol"] = df["symbol"].astype(str).str.upper()
        df["ltp_num"] = to_num(df["ltp"])
        df["ycp_num"] = to_num(df["ycp"]) if "ycp" in df.columns else np.nan
        df["change_num"] = to_num(df["change"]) if "change" in df.columns else np.nan
        df["change_pct"] = np.where(
            df["ycp_num"].notna() & (df["ycp_num"] > 0),
            df["change_num"] / df["ycp_num"] * 100,
            np.nan,
        )

    col1, col2, col3 = st.columns(3)

    # 1) Circuit / Halt Shares
    with col1:
        st.markdown("##### Circuit / Halt Shares")
        if not df.empty and "change_pct" in df.columns:
            cir = df[df["change_pct"].abs() >= 9.0].copy()
            cir = cir.sort_values("change_pct", ascending=False).head(10)
            if not cir.empty:
                rows = []
                for _, r in cir.iterrows():
                    ycp = r.get("ycp_num", np.nan)
                    ltp = r.get("ltp_num", np.nan)
                    upper = (ycp * 1.10) if pd.notna(ycp) else (ltp * 1.10 if pd.notna(ltp) else np.nan)
                    lower = (ycp * 0.90) if pd.notna(ycp) else (ltp * 0.90 if pd.notna(ltp) else np.nan)
                    rows.append({
                        "Code": r["symbol"],
                        "Change %": f"{r['change_pct']:+.2f}%",
                        "LTP": round(ltp, 2) if pd.notna(ltp) else None,
                        "Upper Limit": round(upper, 2) if pd.notna(upper) else None,
                        "Lower Limit": round(lower, 2) if pd.notna(lower) else None,
                        "Volume": int(r["volume"]) if "volume" in r and pd.notna(to_num(r["volume"])) else 0,
                    })
                st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
            else:
                st.caption("No stocks near ±9% circuit range in current feed.")
        else:
            st.caption("Circuit data unavailable.")

    # 2) Upcoming Events
    with col2:
        st.markdown("##### Upcoming Events")
        if isinstance(news_df, pd.DataFrame) and not news_df.empty:
            ndf = news_df.copy()
            ndf.columns = [str(c).strip().lower().replace(" ", "_") for c in ndf.columns]
            tcol = next((c for c in ["title", "headline", "news", "description", "subject"] if c in ndf.columns), None)
            dcol = next((c for c in ["date", "published", "time", "datetime"] if c in ndf.columns), None)
            if tcol:
                events = ndf[ndf[tcol].astype(str).str.lower().str.contains(
                    "agm|board meeting|record date|dividend|earning|result|event", na=False
                )].head(10)
                if events.empty:
                    events = ndf.head(8)
                rows = []
                for _, r in events.iterrows():
                    rows.append({
                        "Date": str(r[dcol])[:10] if dcol and pd.notna(r[dcol]) else "—",
                        "Event / Announcement": str(r[tcol])[:120],
                    })
                st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
            else:
                st.caption("No event headlines found.")
        else:
            st.caption("No upcoming events / news returned.")

    # 3) Block / Large Transactions
    with col3:
        st.markdown("##### Block / Large Transactions")
        if not df.empty:
            bdf = df.copy()
            bdf["value_num"] = to_num(bdf["value"]) if "value" in bdf.columns else 0.0
            bdf["trade_num"] = to_num(bdf["trade"]) if "trade" in bdf.columns else 0.0
            bdf["vol_num"] = to_num(bdf["volume"]) if "volume" in bdf.columns else 0.0
            bdf = bdf[bdf["value_num"] > 0].sort_values("value_num", ascending=False).head(12)
            if not bdf.empty:
                rows = []
                for _, r in bdf.iterrows():
                    rows.append({
                        "Code": r["symbol"],
                        "Price": round(r["ltp_num"], 2) if pd.notna(r["ltp_num"]) else None,
                        "Volume": int(r["vol_num"]) if pd.notna(r["vol_num"]) else 0,
                        "Value (Cr)": round(r["value_num"] / 1e7, 2),
                        "Trades": int(r["trade_num"]) if pd.notna(r["trade_num"]) else 0,
                    })
                st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
                st.caption("Derived from top traded-value feed rows (for reference).")
            else:
                st.caption("No large transaction rows found.")
        else:
            st.caption("No transaction data.")


# ============================================================
# Multi-provider AI calls
# ============================================================

def _extract_error(response):
    try:
        j = response.json()
        if isinstance(j, dict):
            err = j.get("error")
            if isinstance(err, dict):
                return err.get("message") or err.get("type") or str(err)
            if isinstance(err, str):
                return err
            return j.get("message") or response.text[:350]
    except Exception:
        pass
    return (response.text or "").strip()[:350]


def call_provider(provider, api_key, model, prompt, timeout=90):
    system_msg = (
        "You are a cautious Bangladesh DSE equity research analyst. Use only supplied data. "
        "Never invent facts. Return five ranked candidate symbols from the supplied list, "
        "with concise rationale, key risk, and confidence. Clearly say this is research, "
        "not a buy/sell instruction."
    )
    if provider in ("ChatGPT", "Grok", "DeepSeek", "Groq", "OpenRouter"):
        endpoints = {
            "ChatGPT": "https://api.openai.com/v1/chat/completions",
            "Grok": "https://api.x.ai/v1/chat/completions",
            "DeepSeek": "https://api.deepseek.com/chat/completions",
            "Groq": "https://api.groq.com/openai/v1/chat/completions",
            "OpenRouter": "https://openrouter.ai/api/v1/chat/completions",
        }
        url = endpoints[provider]
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        if provider == "OpenRouter":
            headers["HTTP-Referer"] = "https://invest-ai-bd.streamlit.app"
            headers["X-Title"] = "INVEST-AI BD"
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_msg},
                {"role": "user", "content": prompt},
            ],
        }
        try:
            resp = requests.post(
                url,
                headers=headers,
                json={**payload, "temperature": 0.2},
                timeout=timeout,
            )
        except requests.RequestException as exc:
            raise RuntimeError(f"Network error: {exc}")
        if resp.status_code == 400 and (
            "temperature" in resp.text.lower() or "max_tokens" in resp.text.lower()
        ):
            resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
        if resp.status_code >= 400:
            raise RuntimeError(f"HTTP {resp.status_code}: {_extract_error(resp)}")
        data = resp.json()
        return data["choices"][0]["message"]["content"]

    if provider == "Claude":
        url = "https://api.anthropic.com/v1/messages"
        headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        payload = {
            "model": model,
            "max_tokens": 1800,
            "temperature": 0.2,
            "system": system_msg,
            "messages": [{"role": "user", "content": prompt}],
        }
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
        except requests.RequestException as exc:
            raise RuntimeError(f"Network error: {exc}")
        if resp.status_code >= 400:
            raise RuntimeError(f"HTTP {resp.status_code}: {_extract_error(resp)}")
        data = resp.json()
        return "\n".join(x.get("text", "") for x in data.get("content", []))

    if provider == "Gemini":
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        payload = {
            "systemInstruction": {"parts": [{"text": system_msg}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.2, "maxOutputTokens": 1800},
        }
        try:
            resp = requests.post(
                url,
                headers={"Content-Type": "application/json"},
                json=payload,
                timeout=timeout,
            )
        except requests.RequestException as exc:
            raise RuntimeError(f"Network error: {exc}")
        if resp.status_code >= 400:
            raise RuntimeError(f"HTTP {resp.status_code}: {_extract_error(resp)}")
        data = resp.json()
        return "\n".join(
            p.get("text", "")
            for p in data["candidates"][0]["content"]["parts"]
            if "text" in p
        )

    raise ValueError(f"Unsupported provider: {provider}")


def test_provider(provider, api_key, model):
    actual = provider
    if str(provider).startswith("Groq"):
        actual = "Groq"
    elif str(provider).startswith("OpenRouter"):
        actual = "OpenRouter"
    try:
        ans = call_provider(
            actual,
            api_key,
            model,
            "Reply with only the single word: OK",
            timeout=45,
        )
        return True, f"OK (reply: {str(ans).strip()[:60]})"
    except Exception as exc:
        return False, str(exc)
