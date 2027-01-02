import json
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st


def to_num(series):
    if isinstance(series, pd.Series):
        return pd.to_numeric(
            series.astype(str)
            .str.replace(",", "", regex=False)
            .str.replace("%", "", regex=False),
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
        row_str = {str(k): v for k, v in row.items()}
        name = ""
        for k, v in row_str.items():
            kl = k.lower()
            if any(t in kl for t in ("company name", "company_name", "name of company", "security name", "name")):
                if str(v).strip():
                    name = str(v).strip()
                    break
        return {
            "company_name": name,
            "raw": details,
            "flat": row_str,
        }

    if isinstance(details, dict):
        flat = _flatten_dict(details)
        name = ""
        for k, v in flat.items():
            kl = str(k).lower()
            if any(t in kl for t in ("company name", "company_name", "name of company", "security name")):
                name = str(v).strip()
                break
        return {"company_name": name, "raw": details, "flat": flat}

    return {"company_name": "", "raw": details, "flat": {}}


def _normalize_pe_df(pe_df, symbol):
    """
    Safely normalize get_latest_pe() output into a row matching symbol,
    or return a key-value dict if the PE dataframe has no symbol column.
    """
    if pe_df is None or not isinstance(pe_df, pd.DataFrame) or pe_df.empty:
        return {}

    df = pe_df.copy()
    df.columns = [str(c).strip() for c in df.columns]

    sym_cols = [
        c for c in df.columns
        if "symbol" in str(c).lower() or "code" in str(c).lower() or "trading" in str(c).lower()
    ]

    if sym_cols:
        sc = sym_cols[0]
        hit = df[df[sc].astype(str).str.upper().str.strip().eq(str(symbol).upper())]
        if not hit.empty:
            return {f"P/E {str(k)}": v for k, v in hit.iloc[0].items() if pd.notna(v)}
        # A symbol-bearing table must match the requested symbol exactly.
        return {}

    # Without a symbol key, do not assign an unverified P/E row to a company.
    return {}


def render_fundamentals(details, pe_df, symbol, history):
    profile = extract_profile(details)
    flat = profile.get("flat") or {}
    if not flat and isinstance(details, dict):
        flat = _flatten_dict(details)

    pe_map = _normalize_pe_df(pe_df, symbol)
    if pe_map:
        flat.update(pe_map)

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
    if not cols:
        return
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
    if df.empty or "close" not in df.columns:
        return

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
        if not details.empty:
            tables.append(details)
    elif isinstance(details, dict):
        for k, v in details.items():
            kl = str(k).lower()
            if isinstance(v, pd.DataFrame) and not v.empty and any(
                t in kl for t in ("share", "holding", "owner", "sponsor")
            ):
                tables.append(v)
            elif isinstance(v, list) and v and isinstance(v[0], dict) and any(
                t in kl for t in ("share", "holding", "owner", "sponsor")
            ):
                tables.append(pd.DataFrame(v))
            elif isinstance(v, dict) and any(
                t in kl for t in ("share", "holding", "owner", "sponsor")
            ):
                sub = pd.DataFrame(v)
                if not sub.empty:
                    tables.append(sub)

    if not tables:
        st.info("No tabular shareholding section returned by provider.")
        return

    for i, t in enumerate(tables):
        st.markdown(f"##### Shareholding table {i + 1}")
        st.dataframe(t, use_container_width=True, hide_index=True)


def render_news_cards(news_df, symbol):
    if news_df is None or not isinstance(news_df, pd.DataFrame) or news_df.empty:
        st.info("No news returned by provider.")
        return
    view = news_df.copy()
    symbol_cols = [c for c in view.columns if str(c).strip().lower() in ("symbol", "trading_code", "code", "ticker")]
    if symbol_cols:
        view = view[view[symbol_cols[0]].astype(str).str.upper().str.strip().eq(str(symbol).upper().strip())]
    if view.empty:
        st.info(f"No news specifically tagged to {symbol} was returned.")
        return
    st.dataframe(view.head(30), use_container_width=True, hide_index=True)


def render_profile(details):
    if details is None:
        return
    flat = _flatten_dict(details)
    if not flat:
        st.info("No profile details.")
        return
    for k, v in list(flat.items())[:60]:
        st.write(f"**{k}:** {v}")


def call_provider(provider, api_key, model, prompt, timeout=60):
    """Call only the explicitly selected AI provider; return its text response."""
    provider_name = str(provider).strip().lower()
    if not api_key or not model or not prompt:
        raise ValueError("Provider key, model and prompt are required.")
    if provider_name == "groq":
        from groq import Groq
        client = Groq(api_key=api_key, timeout=timeout)
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": "You are a cautious equity research assistant. Use only supplied evidence and state uncertainty."},
                {"role": "user", "content": str(prompt)},
            ],
            temperature=0.2,
        )
        return response.choices[0].message.content or ""
    if provider_name == "gemini":
        import requests
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        response = requests.post(
            url,
            params={"key": api_key},
            json={"contents": [{"parts": [{"text": str(prompt)}]}],
                  "generationConfig": {"temperature": 0.2}},
            timeout=timeout,
        )
        response.raise_for_status()
        payload = response.json()
        return payload["candidates"][0]["content"]["parts"][0]["text"]
    if provider_name == "anthropic":
        import requests
        response = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": api_key, "anthropic-version": "2023-06-01",
                     "content-type": "application/json"},
            json={"model": model, "max_tokens": 1800, "temperature": 0.2,
                  "messages": [{"role": "user", "content": str(prompt)}]},
            timeout=timeout,
        )
        response.raise_for_status()
        payload = response.json()
        return "\n".join(x.get("text", "") for x in payload.get("content", []) if x.get("type") == "text")
    compatible = {
        "openai": "https://api.openai.com/v1/chat/completions",
        "xai": "https://api.x.ai/v1/chat/completions",
        "deepseek": "https://api.deepseek.com/chat/completions",
    }
    if provider_name in compatible:
        import requests
        response = requests.post(
            compatible[provider_name],
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={"model": model, "temperature": 0.2, "messages": [
                {"role": "system", "content": "You are a cautious Bangladesh equity research assistant. Use only supplied evidence and state uncertainty."},
                {"role": "user", "content": str(prompt)},
            ]},
            timeout=timeout,
        )
        response.raise_for_status()
        payload = response.json()
        return payload["choices"][0]["message"]["content"] or ""
    raise ValueError(f"Unsupported AI provider: {provider}")
