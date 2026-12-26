# stock_helpers.py
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st


def _to_num(val):
    if val is None:
        return np.nan
    if isinstance(val, (int, float, np.number)):
        return float(val)
    s = str(val).replace(",", "").replace("%", "").strip()
    if s in ("", "-", "None", "nan", "NaN", "N/A", "n/a"):
        return np.nan
    try:
        return float(s)
    except Exception:
        return np.nan


def find_value_by_tokens(obj, tokens, max_depth=5):
    if max_depth < 0 or obj is None:
        return None
    if isinstance(obj, dict):
        for k, v in obj.items():
            name = str(k).lower().replace("_", " ")
            if any(t in name for t in tokens) and not isinstance(v, (dict, list, tuple, pd.DataFrame)):
                if v is not None and str(v).strip() != "":
                    return v
        for k, v in obj.items():
            res = find_value_by_tokens(v, tokens, max_depth - 1)
            if res is not None:
                return res
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            res = find_value_by_tokens(item, tokens, max_depth - 1)
            if res is not None:
                return res
    return None


def _scan_dataframes_for_fundamentals(obj):
    found = {}
    if isinstance(obj, pd.DataFrame) and not obj.empty:
        cols_lower = {str(c).lower(): c for c in obj.columns}
        field_col = next(
            (cols_lower[c] for c in cols_lower if any(x in c for x in ("field", "metric", "particular", "description"))),
            None,
        )
        val_col = next(
            (cols_lower[c] for c in cols_lower if any(x in c for x in ("value", "amount", "figure", "data"))),
            None,
        )
        if field_col and val_col:
            for _, row in obj.iterrows():
                f = str(row[field_col]).strip()
                v = row[val_col]
                if f and f.lower() != "nan":
                    found[f] = v
    elif isinstance(obj, dict):
        for v in obj.values():
            found.update(_scan_dataframes_for_fundamentals(v))
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            found.update(_scan_dataframes_for_fundamentals(item))
    return found


def render_fundamentals(details, pe_norm=None, selected_symbol=""):
    st.markdown("##### Key Fundamentals (StockNow-style)")
    df_fields = _scan_dataframes_for_fundamentals(details)

    def get_metric(tokens, label_aliases):
        for k, v in df_fields.items():
            kl = str(k).lower()
            if any(t in kl for t in tokens) or any(a.lower() in kl for a in label_aliases):
                num = _to_num(v)
                if pd.notna(num):
                    return num
        v = find_value_by_tokens(details, tokens)
        if v is not None:
            num = _to_num(v)
            if pd.notna(num):
                return num
        return None

    metrics = {}
    metric_defs = [
        ("EPS", ["eps", "earning per share"], ["earning", "eps"]),
        ("NAV", ["nav", "net asset value", "net asset"], ["nav"]),
        ("P/E", ["pe", "p/e", "price earnings", "price to earnings"], ["p/e", "pe ratio"]),
        ("Dividend", ["dividend", "cash dividend"], ["dividend"]),
        ("Dividend Yield %", ["yield", "dividend yield"], ["yield"]),
        ("Market Cap", ["market cap", "market capitalization"], ["market cap"]),
        ("Paid-up Capital", ["paid up", "paidup", "paid_up"], ["paid up"]),
        ("Reserve & Surplus", ["reserve", "surplus", "retained earnings"], ["reserve"]),
        ("Total Shares", ["total shares", "total no", "outstanding", "securities"], ["shares"]),
        ("Face Value", ["face value", "nominal value"], ["face value"]),
        ("Free Float %", ["free float"], ["free float"]),
        ("Listing Year", ["listing", "listed year"], ["listing"]),
    ]
    for label, tokens, aliases in metric_defs:
        val = get_metric(tokens, aliases)
        if val is not None and pd.notna(val):
            metrics[label] = val

    if isinstance(pe_norm, pd.DataFrame) and not pe_norm.empty:
        code_col = next((c for c in ["symbol", "trading_code", "code"] if c in pe_norm.columns), None)
        if code_col:
            match = pe_norm[pe_norm[code_col].astype(str).str.upper().eq(str(selected_symbol).upper())]
            if not match.empty:
                row = match.iloc[-1]
                for col in pe_norm.columns:
                    cl = str(col).lower()
                    if "pe" in cl or "eps" in cl:
                        num = _to_num(row[col])
                        if pd.notna(num):
                            lbl = "P/E" if ("pe" in cl and "eps" not in cl) else ("EPS" if "eps" in cl else str(col).title())
                            metrics.setdefault(lbl, num)

    if metrics:
        m_items = list(metrics.items())
        top = m_items[:4]
        cols = st.columns(len(top))
        for col, (k, v) in zip(cols, top):
            col.metric(k, f"{v:,.2f}")
        st.dataframe(
            pd.DataFrame([{"Fundamental": k, "Value": v} for k, v in m_items]),
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.caption("No standard fundamental fields (EPS, NAV, P/E, etc.) were recognized in the provider response.")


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
        st.info("Open/High/Low columns were not returned by the history feed; showing Close & Volume fallback.")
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
    if provider in ("ChatGPT", "Grok", "DeepSeek", "Groq"):
        endpoints = {
            "ChatGPT": "https://api.openai.com/v1/chat/completions",
            "Grok": "https://api.x.ai/v1/chat/completions",
            "DeepSeek": "https://api.deepseek.com/chat/completions",
            "Groq": "https://api.groq.com/openai/v1/chat/completions",
        }
        url = endpoints[provider]
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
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
    actual = "Groq" if str(provider).startswith("Groq") else provider
    try:
        ans = call_provider(actual, api_key, model, "Reply with only the single word: OK", timeout=45)
        return True, f"OK (reply: {str(ans).strip()[:60]})"
    except Exception as exc:
        return False, str(exc)
