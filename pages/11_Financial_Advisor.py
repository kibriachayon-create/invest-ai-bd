"""INVEST-AI BD | Personal Financial Advisor (additive page)."""
from __future__ import annotations

import json
from datetime import date, timedelta

import numpy as np
import pandas as pd
import streamlit as st
from navigation import render_page_header

import db
import intelligence_engine as intel
import stock_helpers
from advisor_engine import extract_fundamentals, score_long_term, score_short_term, position_size
from common import bd_functions, norm_prices, get_history, DHAKA

st.set_page_config(page_title="Financial Advisor | INVEST-AI BD", page_icon="🧭", layout="wide")

render_page_header()
db.init_db()
intel.init_intelligence_schema()
investment_profile = intel.load_profile()

st.title("🧭 Personal Financial Advisor")
st.caption("DSE research assistant · Separate short-term trading and long-term investing views · You make the final decision")

fns, import_error = bd_functions()
if import_error:
    st.error(f"BDShare is unavailable: {import_error}")
    st.stop()


def _safe_call(name, *args):
    fn = fns.get(name)
    if not fn:
        return None, f"Provider function unavailable: {name}"
    try:
        return fn(*args), None
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"


@st.cache_data(ttl=120, show_spinner=False)
def load_advisor_snapshot():
    main, e1 = _safe_call("get_current_trade_data")
    backup, e2 = _safe_call("get_last_trade_price_data")
    frames = []
    for raw, label in ((main, "Current trade feed"), (backup, "Fallback (unverified)")):
        df = norm_prices(raw)
        if not df.empty:
            df["price_source"] = label
            frames.append(df)
    if not frames:
        return pd.DataFrame(), [e1, e2]
    prices = pd.concat(frames, ignore_index=True)
    prices["symbol"] = prices["symbol"].astype(str).str.upper().str.strip()
    prices = prices.drop_duplicates("symbol", keep="first")
    # Keep only the primary current trade-feed symbols eligible for fresh trade plans.
    return prices, [e1, e2]


@st.cache_data(ttl=600, show_spinner=False)
def load_advisor_details(symbol):
    details, err = _safe_call("get_company_details", symbol)
    return details, err


@st.cache_data(ttl=3600, show_spinner=False)
def load_advisor_pe():
    data, err = _safe_call("get_latest_pe")
    return data, err


prices, feed_errors = load_advisor_snapshot()
if prices.empty:
    st.error("No DSE symbol/price feed returned. Refresh later; no recommendations are generated without market data.")
    for err in feed_errors:
        if err: st.caption(err)
    st.stop()

symbols = sorted(prices.symbol.dropna().unique().tolist())
current_feed_symbols = sorted(prices.loc[prices.price_source.eq("Current trade feed"), "symbol"].unique().tolist())
if not current_feed_symbols:
    st.warning("Only fallback/unverified prices were returned. Trade plans are disabled until the current trade feed is available.")

with st.expander("Your investment settings", expanded=False):
    st.subheader("Personal risk and capital settings")
    default_capital = max(0.0, float(investment_profile.get("capital_bdt", 50000)))
    default_risk = min(3.0, max(0.25, float(investment_profile.get("max_position_risk_pct", 1.0))))
    horizon_options = [5, 7, 10, 15, 20]
    default_horizon = int(investment_profile.get("short_horizon", 10))
    horizon_index = horizon_options.index(default_horizon) if default_horizon in horizon_options else 2
    capital = st.number_input("Available capital (BDT)", min_value=0.0, value=default_capital, step=5000.0, help="Prefilled from My Investment Mandate. You can override it for this analysis.")
    risk_pct = st.number_input("Maximum capital risk per idea (%)", min_value=0.25, max_value=3.0, value=default_risk, step=0.25)
    horizon = st.selectbox("Short-term holding horizon", horizon_options, index=horizon_index, format_func=lambda x: f"{x} trading sessions")
    st.caption("Trade sizing is the lower of capital affordability and the selected loss budget. Fees, slippage and market gaps are not included.")
    refresh = st.button("Refresh DSE data", use_container_width=True)
if refresh:
    st.cache_data.clear()
    st.rerun()

st.warning("Research output only. DSE feed timestamps and fundamentals may be delayed or incomplete. Never treat target prices as guaranteed; verify price, liquidity, disclosures and execution conditions before trading.")

# Tabs keep the mobile workflow short.
tab_short, tab_long, tab_stock, tab_method = st.tabs(["⚡ Short-term", "🌱 Long-term", "🔎 Stock review", "📘 Method & data"])

with tab_short:
    st.subheader("Short-term opportunity finder")
    st.write("Screens current-feed symbols using recent price history. Candidate plans are derived from ATR-like volatility and recent 20-session support/resistance.")
    scan_count = st.selectbox("Universe to scan", [25, 50, 100, 200, "All current-feed symbols"], index=1)
    if st.button("Run short-term scan", type="primary", use_container_width=True):
        scan_symbols = current_feed_symbols if scan_count == "All current-feed symbols" else current_feed_symbols[:int(scan_count)]
        rows, failures = [], []
        progress = st.progress(0)
        status = st.empty()
        end = date.today()
        start = end - timedelta(days=550)
        for i, sym in enumerate(scan_symbols):
            status.write(f"Analysing {sym} · {i + 1}/{len(scan_symbols)}")
            hist, err = get_history(sym, 550)
            if hist is None or hist.empty or "date" not in hist.columns or "close" not in hist.columns:
                failures.append({"Symbol": sym, "Issue": err or "Historical OHLC data unavailable"})
            else:
                hist = hist.copy()
                hist["date"] = pd.to_datetime(hist["date"], errors="coerce")
                hist["close"] = pd.to_numeric(hist["close"], errors="coerce")
                hist = hist.dropna(subset=["date", "close"])
                hist = hist[hist["close"].gt(0)].sort_values("date")
                if hist.empty:
                    failures.append({"Symbol": sym, "Issue": "No valid dated positive closing prices"})
                else:
                    latest_history_date = hist["date"].max().normalize()
                    today_dhaka = pd.Timestamp.now(tz="Asia/Dhaka").tz_localize(None).normalize()
                    history_age = (today_dhaka - latest_history_date).days
                    if latest_history_date > today_dhaka:
                        failures.append({"Symbol": sym, "Issue": "Future-dated history excluded"})
                    elif history_age > 5:
                        failures.append({"Symbol": sym, "Issue": f"Stale history ({history_age} days; maximum 5)"})
                    elif len(hist) < 20:
                        failures.append({"Symbol": sym, "Issue": "Insufficient technical history"})
                    else:
                        plan = score_short_term(hist)
                        if plan:
                            plan["Symbol"] = sym
                            plan["Latest history date"] = latest_history_date.date()
                            plan["History age (days)"] = history_age
                            rows.append(plan)
                        else:
                            failures.append({"Symbol": sym, "Issue": "Insufficient technical indicators"})
            progress.progress((i + 1) / max(len(scan_symbols), 1))
        status.empty(); progress.empty()
        result = pd.DataFrame(rows)
        if not result.empty:
            result = result.sort_values(["score", "risk_reward"], ascending=[False, False]).reset_index(drop=True)
            result.insert(0, "Rank", np.arange(1, len(result) + 1))
        st.session_state["advisor_short_scan"] = result
        st.session_state["advisor_short_failures"] = pd.DataFrame(failures)
        st.session_state["advisor_short_scan_at"] = pd.Timestamp.now(tz="Asia/Dhaka").strftime("%Y-%m-%d %H:%M")

    result = st.session_state.get("advisor_short_scan", pd.DataFrame())
    if not result.empty:
        st.caption(f"Last scan: {st.session_state.get('advisor_short_scan_at', 'Unknown')} · {len(result)} analysed candidates")
        show_cols = ["Rank", "Symbol", "score", "action", "price", "entry_low", "entry_high", "stop", "target1", "target2", "risk_reward", "rsi", "volume_ratio"]
        display = result[[c for c in show_cols if c in result]].rename(columns={"score":"Score", "action":"Signal", "price":"Latest close", "entry_low":"Entry low", "entry_high":"Entry high", "stop":"Stop-loss", "target1":"Target 1", "target2":"Target 2", "risk_reward":"R/R", "rsi":"RSI", "volume_ratio":"Volume x"})
        st.dataframe(display, use_container_width=True, hide_index=True)
        st.download_button("Download short-term scan CSV", result.to_csv(index=False).encode("utf-8-sig"), "invest_ai_short_term_scan.csv", "text/csv")
        selected = st.selectbox("Explain a candidate", result.Symbol.tolist(), key="short_explain_symbol")
        plan = result[result.Symbol.eq(selected)].iloc[0].to_dict()
        c1,c2,c3,c4 = st.columns(4)
        c1.metric("Technical score", f"{plan['score']:.1f}/100")
        c2.metric("Entry zone", f"{plan['entry_low']:.2f}–{plan['entry_high']:.2f}")
        c3.metric("Stop-loss", f"{plan['stop']:.2f}")
        c4.metric("Risk/reward", f"{plan['risk_reward']:.2f}" if np.isfinite(plan['risk_reward']) else "—")
        sizing = position_size(float(capital), float(plan['entry_high']), float(plan['stop']), float(risk_pct))
        st.markdown(f"**Position sizing:** {sizing['quantity']:,} shares · Approximate value ৳{sizing['position_value']:,.2f} · Estimated loss at stop ৳{sizing['loss_at_stop']:,.2f}")
        st.markdown("**Reasons from observed data**")
        for reason in plan.get("reasons", []): st.write(f"• {reason}")
        for warning in plan.get("warnings", []): st.warning(warning)
        st.info(f"Plan horizon: approximately {horizon} trading sessions. A close below the stop or changed market conditions invalidates this scenario; stops may not execute at the exact level.")
    else:
        st.info("Run a scan to populate short-term candidates. No sample recommendations are shown.")
    failures = st.session_state.get("advisor_short_failures", pd.DataFrame())
    if not failures.empty:
        with st.expander(f"Data gaps ({len(failures)} symbols)"):
            st.dataframe(failures, use_container_width=True, hide_index=True)

with tab_long:
    st.subheader("Long-term fundamental quality screener")
    st.write("Screens company-detail and P/E fields actually returned by BDShare. Missing fields are excluded from scoring and listed as missing.")
    long_count = st.selectbox("Companies to review", [25, 50, 100, "All current-feed symbols"], index=0, key="long_universe")
    if st.button("Run fundamental scan", type="primary", use_container_width=True):
        scan_symbols = current_feed_symbols if long_count == "All current-feed symbols" else current_feed_symbols[:int(long_count)]
        pe_data, pe_error = load_advisor_pe()
        rows, gaps = [], []
        progress = st.progress(0); status = st.empty()
        for i, sym in enumerate(scan_symbols):
            status.write(f"Reviewing fundamentals for {sym} · {i + 1}/{len(scan_symbols)}")
            details, err = load_advisor_details(sym)
            metrics = extract_fundamentals(details, pe_data, sym)
            scored = score_long_term(metrics)
            if scored.get("score") is None or scored.get("coverage", 0) < 70 or not np.isfinite(metrics.get("eps", np.nan)) or metrics["eps"] <= 0:
                gaps.append({"Symbol":sym,"Issue":err or f"Insufficient coverage ({scored.get('coverage', 0)}%) or non-positive/missing EPS"})
            else:
                rows.append({"Symbol":sym,"Fundamental score":scored["score"],"Rating":scored["rating"],"Coverage %":scored["coverage"],**metrics,"Missing fields":", ".join(scored["missing"])})
            progress.progress((i+1)/max(len(scan_symbols),1))
        status.empty(); progress.empty()
        out=pd.DataFrame(rows)
        if not out.empty:
            out=out.sort_values(["Fundamental score","Coverage %"],ascending=[False,False]).reset_index(drop=True)
            out.insert(0,"Rank",np.arange(1,len(out)+1))
        st.session_state["advisor_long_scan"]=out
        st.session_state["advisor_long_gaps"]=pd.DataFrame(gaps)
        st.session_state["advisor_long_scan_at"]=pd.Timestamp.now(tz="Asia/Dhaka").strftime("%Y-%m-%d %H:%M")
    out=st.session_state.get("advisor_long_scan",pd.DataFrame())
    if not out.empty:
        st.caption(f"Last scan: {st.session_state.get('advisor_long_scan_at','Unknown')} · {len(out)} companies with identifiable fields")
        st.dataframe(out,use_container_width=True,hide_index=True)
        st.download_button("Download long-term scan CSV",out.to_csv(index=False).encode("utf-8-sig"),"invest_ai_long_term_scan.csv","text/csv")
        st.caption("These are company-quality screens, not fair-value estimates. Sector-specific valuation and audited multi-year statements should be reviewed before investing.")
    else:
        st.info("Run a fundamental scan. An insufficient-data result is not a poor-company conclusion; it means the provider fields could not support scoring.")
    gaps=st.session_state.get("advisor_long_gaps",pd.DataFrame())
    if not gaps.empty:
        with st.expander(f"Missing fundamental data ({len(gaps)} companies)"):
            st.dataframe(gaps,use_container_width=True,hide_index=True)

with tab_stock:
    st.subheader("Individual stock decision sheet")
    symbol=st.selectbox("Choose a DSE company",symbols,key="advisor_single_symbol")
    if st.button("Analyse selected company",type="primary",use_container_width=True):
        hist, hist_err=get_history(symbol,550)
        details, detail_err=load_advisor_details(symbol)
        pe_data, pe_err=load_advisor_pe()
        st.session_state["advisor_selected_result"]={"symbol":symbol,"history":hist,"history_error":hist_err,"details":details,"detail_error":detail_err,"pe":pe_data,"pe_error":pe_err}
    chosen=st.session_state.get("advisor_selected_result")
    if chosen and chosen.get("symbol")==symbol:
        hist=chosen["history"]
        if hist is not None and not hist.empty:
            tech=score_short_term(hist)
            long=score_long_term(extract_fundamentals(chosen["details"],chosen["pe"]))
            a,b=st.columns(2)
            with a:
                st.markdown("**Short-term view**")
                st.metric("Technical score",f"{tech['score']:.1f}/100" if tech else "Insufficient data")
                if tech:
                    st.write(f"Signal: **{tech['action']}**")
                    st.write(f"Entry: ৳{tech['entry_low']:.2f}–{tech['entry_high']:.2f}")
                    st.write(f"Stop: ৳{tech['stop']:.2f} · Target 1: ৳{tech['target1']:.2f} · Target 2: ৳{tech['target2']:.2f}")
                    for x in tech['reasons']: st.write(f"• {x}")
            with b:
                st.markdown("**Long-term view**")
                st.metric("Fundamental score",f"{long['score']:.1f}/100" if long['score'] is not None else "Insufficient data")
                st.write(f"Rating: **{long['rating']}** · Data coverage: {long['coverage']}%")
                for x in long['reasons']: st.write(f"• {x}")
                if long['missing']: st.warning("Missing: " + ", ".join(long['missing']))
            st.divider()
            st.markdown("**AI explanation (optional; reuses your existing Groq secret)**")
            if st.button("Generate AI explanation",key="advisor_ai_explain"):
                key=""
                for name in ("GROQ_COMPARE_API_KEY","GROQ_API_KEY"):
                    try: key=st.secrets.get(name,"") or key
                    except Exception: pass
                if not key:
                    st.info("No Groq API key in Streamlit Secrets. The rule-based report above remains available without AI.")
                else:
                    context={"symbol":symbol,"latest_history_date":str(hist.date.iloc[-1]) if "date" in hist else "unknown","short_term":tech,"long_term":long,"fundamentals":extract_fundamentals(chosen['details'],chosen['pe'])}
                    prompt=("You are a cautious Bangladesh equity research assistant. Explain ONLY the supplied values; "
                            "do not invent facts, earnings, fair values, prices, or catalysts. Compare short- and long-term suitability. "
                            "State the evidence, missing data, thesis risks, and what would invalidate the thesis. "
                            "Do not promise returns. Output concise markdown. Context: "+json.dumps(context,default=str))
                    try:
                        answer=stock_helpers.call_provider("Groq",str(key),"openai/gpt-oss-120b",prompt,timeout=60)
                        st.session_state["advisor_ai_answer"]=answer
                    except Exception as exc: st.error(f"AI request failed: {exc}")
            if st.session_state.get("advisor_ai_answer"):
                st.markdown(st.session_state["advisor_ai_answer"])
        else:
            st.error(chosen.get("history_error") or "Historical prices unavailable.")

with tab_method:
    st.subheader("How the advisor works")
    st.markdown("""
    **Short-term score (0–100):** RSI (15), MACD (15), SMA20 (12), SMA50 (12), EMA trend (14), volume confirmation (12), and 20-session momentum (10). Scores are normalized over available components; coverage is shown implicitly by warnings.

    **Long-term score (0–100):** EPS (12), P/E (12), NAV (8), ROE (12), ROA (8), debt/equity (10), operating cash flow (10), revenue growth (8), profit growth (10), dividend (10). Only reliably identified fields contribute. The coverage % is the actual weight available, not the confidence of the investment.

    **Trade levels:** stop-loss is based on recent volatility and 20-session support. Targets use recent resistance and risk multiples. These are scenario levels, not price predictions. Position size is capped by both available capital and the selected risk budget.

    **Data limitations:** BDShare historical data may be stale, incomplete or revised. Company-details field names can differ; the parser is intentionally conservative. Verify company disclosures and current prices before acting.
    """)
    st.caption("Current trade feed is distinguished from fallback price data. No plan is generated from fallback-only prices.")
