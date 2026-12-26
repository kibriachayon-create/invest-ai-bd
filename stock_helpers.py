# stock_helpers.py
import math
import re

import numpy as np
import pandas as pd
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

    # clean out NaN/None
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
    st.markdown("##### Fundamentals & Key Metrics (StockNow-style)")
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
                color = "normal"
                delta_txt = f"{arrow} {ch:+.2f}%"
            col.metric(label, f"{val:.2f}%", delta_txt)

    rows = []
    for key, label in cat_order:
        rows.append({
            "Category": label,
            "Latest %": res["latest_values"].get(key),
            "Change %": res["changes"].get(key),
            "Positive": ("Yes" if res["changes"].get(key, 0) > 0 else ("No" if res["changes"].get(key, 0) < 0 else "Unchanged"))
            if key in res["changes"] else "—",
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
                increasing_line_color="#53d6a0",
                decreasing_line_color="#ef6f6c",
            )
        )
        for ma_col, color in [("SMA20", "#75a9ff"), ("SMA50", "#d8b879")]:
            if ma_col in df.columns and df[ma_col].notna().any():
                fig.add_trace(go.Scatter(x=df["date"], y=df[ma_col], name=ma_col, line=dict(width=1.4, color=color)))
        if "volume" in df.columns and df["volume"].notna().any():
            fig.add_trace(
                go.Bar(
                    x=df["date"],
                    y=df["volume"],
                    name="Volume",
                    yaxis="y2",
                    marker_color="rgba(117,169,255,0.35)",
                )
            )
        fig.update_layout(
            title=f"{selected_symbol} · Candlestick & Volume (StockNow-style)",
            xaxis_title="Date",
            yaxis_title="Price (BDT)",
            yaxis2=dict(title="Volume", overlaying="y", side="right", showgrid=False),
            xaxis_rangeslider_visible=False,
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            height=430,
            margin=dict(l=12, r=12, t=55, b=12),
        )
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("Open/High/Low columns were not returned; showing Close & Volume fallback.")
        if "date" in df.columns and "close" in df.columns:
            fallback = go.Figure()
            fallback.add_trace(go.Scatter(x=df["date"], y=df["close"], name="Close", line=dict(color="#55d6d0", width=2.2)))
            if "volume" in df.columns and df["volume"].notna().any():
                fallback.add_trace(go.Bar(x=df["date"], y=df["volume"], name="Volume", yaxis="y2", opacity=0.35))
            fallback.update_layout(
                title=f"{selected_symbol} · Close & Volume",
                xaxis_title="Date",
                yaxis_title="Price (BDT)",
                yaxis2=dict(title="Volume", overlaying="y", side="right", showgrid=False),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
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
        base = start_close
        for m in range(1, 13):
            if m in monthly.index:
                val = (monthly.loc[m] / base - 1) * 100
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
        xaxis=dict(tickmode="array", tickvals=list(range(1, 13)), ticktext=["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]),
        yaxis_title="Return %",
        height=340,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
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
            color = "#53d6a0"
        elif neg > pos:
            sentiment = "Negative"
            color = "#ef6f6c"
        else:
            sentiment = "Neutral"
            color = "#9db0c4"
        with st.container(border=True):
            st.markdown(f"**{title}**")
            st.caption(f"{symbol} · {dt} · Possible sentiment: <span style='color:{color}'>{sentiment}</span>", unsafe_allow_html=True)


# ============================================================
# Multi-provider AI calls (Groq, OpenRouter, OpenAI, Claude, Gemini, etc.)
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
            resp = requests.post(url, headers=headers, json={**payload, "temperature": 0.2}, timeout=timeout)
        except requests.RequestException as exc:
            raise RuntimeError(f"Network error: {exc}")
        if resp.status_code == 400 and ("temperature" in resp.text.lower() or "max_tokens" in resp.text.lower()):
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
            resp = requests.post(url, headers={"Content-Type": "application/json"}, json=payload, timeout=timeout)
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
        ans = call_provider(actual, api_key, model, "Reply with only the single word: OK", timeout=45)
        return True, f"OK (reply: {str(ans).strip()[:60]})"
    except Exception as exc:
        return False, str(exc)
