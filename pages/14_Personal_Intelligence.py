"""Personal AI Investment & Economic Intelligence workspace."""
from __future__ import annotations

import json
from datetime import date

import pandas as pd
import streamlit as st

st.set_page_config(page_title="Personal Intelligence | INVEST-AI BD", page_icon="🧠", layout="wide")

import db
import intelligence_engine as intel
import macro_data
from common import get_history, get_market_snapshot
from navigation import render_page_header

@st.cache_data(ttl=3600, show_spinner=False)
def load_official_macro_data():
    return macro_data.fetch_official_macro_data()


def build_official_macro_context():
    sources = load_official_macro_data()
    output = {}
    for name, result in sources.items():
        output[name] = {
            "status": result.get("status"),
            "url": result.get("url"),
            "fetched_at": result.get("fetched_at"),
            "rows": result["table"].head(15).to_dict("records") if result.get("status") == "LIVE_SOURCE" else [],
            "error": result.get("error"),
        }
    return output


db.init_db()
intel.init_intelligence_schema()
render_page_header()

st.title("Personal Investment Intelligence")
st.caption("A private workspace for your investment mandate, evidence-led recommendations, Bangladesh macro observations and measurable learning.")

profile = intel.load_profile()
tabs = st.tabs(["My Investment Mandate", "Recommendation Journal", "Learning & Accuracy", "Economic Intelligence", "AI Assistant", "Stock Comparison"])

with tabs[0]:
    st.subheader("Investment profile")
    st.caption("These settings are stored in the app database and can be updated at any time.")
    with st.form("investment_profile_form"):
        c1, c2, c3 = st.columns(3)
        capital = c1.number_input("Available Capital (BDT)", min_value=0.0, value=float(profile.get("capital_bdt", 50000)), step=5000.0)
        risk = c2.selectbox("Risk Preference", ["Conservative", "Moderate", "Growth"], index=["Conservative", "Moderate", "Growth"].index(profile.get("risk_preference", "Moderate")) if profile.get("risk_preference", "Moderate") in ["Conservative", "Moderate", "Growth"] else 1)
        max_risk = c3.number_input("Maximum Portfolio Risk Per Position (%)", min_value=0.1, max_value=10.0, value=float(profile.get("max_position_risk_pct", 1.0)), step=0.1)
        short_horizon = st.selectbox("Short-Term Strategy Horizon", [5, 7, 10, 15, 20], index=[5,7,10,15,20].index(int(profile.get("short_horizon", 10))) if str(profile.get("short_horizon", "10")).isdigit() and int(profile.get("short_horizon", 10)) in [5,7,10,15,20] else 2, format_func=lambda x: f"{x} Trading Sessions")
        long_horizon = st.selectbox("Long-Term Review Horizon", [60, 90, 120, 180, 250], index=[60,90,120,180,250].index(int(profile.get("long_horizon", 180))) if str(profile.get("long_horizon", "180")).isdigit() and int(profile.get("long_horizon", 180)) in [60,90,120,180,250] else 3, format_func=lambda x: f"{x} Trading Sessions")
        objective = st.text_area("Investment Objective", value=profile.get("objective", "Balance risk-adjusted growth with capital protection."), max_chars=1000)
        if st.form_submit_button("Save Investment Mandate", type="primary"):
            intel.save_profile({"capital_bdt": capital, "risk_preference": risk, "max_position_risk_pct": max_risk, "short_horizon": short_horizon, "long_horizon": long_horizon, "objective": objective})
            st.success("Investment mandate saved.")

    st.markdown("#### Current portfolio context")
    prices, _, _, feed_error = get_market_snapshot()
    price_lookup = {}
    if not prices.empty and "price_source" in prices:
        trusted = prices[prices["price_source"].eq("Current trade feed")]
        price_lookup = dict(zip(trusted["symbol"], trusted["ltp"]))
    summary = db.portfolio_summary(price_lookup)
    a, b, c = st.columns(3)
    a.metric("Positions", summary.get("position_count", 0))
    b.metric("Market Value (BDT)", f"{summary.get('total_market_value', 0):,.2f}")
    c.metric("Unrealised P/L (BDT)", "—" if summary.get("total_unrealized_pl") is None else f"{summary['total_unrealized_pl']:,.2f}")
    if feed_error:
        st.warning(f"Market feed unavailable: {feed_error}")
    if summary.get("rows"):
        st.dataframe(pd.DataFrame(summary["rows"]), use_container_width=True, hide_index=True)
        try:
            from risk import check_portfolio_risks
            alerts = check_portfolio_risks(summary, max_weight_pct=25.0)
            if alerts:
                st.warning("Portfolio risk review: " + " ".join(alerts))
            else:
                st.success("No concentration / drawdown alerts under the default 25% position-weight and 15% loss checks.")
        except Exception as exc:
            st.info(f"Portfolio risk checks unavailable: {type(exc).__name__}")
    else:
        st.info("No holdings have been recorded yet. Add transactions in Portfolio to enable portfolio-aware analysis.")
    if summary.get("rows") and st.button("Generate AI Portfolio Review", type="primary"):
        api_key = ""
        try:
            api_key = str(st.secrets.get("GROQ_API_KEY", "") or "").strip()
        except Exception:
            pass
        import os
        api_key = api_key or os.getenv("GROQ_API_KEY", "").strip()
        if not api_key:
            st.warning("Configure GROQ_API_KEY in Streamlit Secrets to enable AI portfolio review.")
        else:
            try:
                from ai_context import build_portfolio_context
                from stock_helpers import call_provider
                mandate = intel.load_profile()
                trading_history = intel.personal_trading_summary()
                prompt = (
                    "Review this Bangladesh DSE portfolio cautiously. Give each holding an ADD-FOR-RESEARCH / HOLD / REVIEW / REDUCE / SELL-FOR-FURTHER-RESEARCH assessment, "
                    "but do not issue an automatic trade instruction. Explain concentration, unrealised performance, data gaps, "
                    "and what issuer disclosures or price evidence would change the view. Do not invent fundamentals, news, targets or catalysts. "
                    "If a price is missing, explicitly say so. Consider this investment mandate: "
                    + json.dumps(mandate, ensure_ascii=False)
                    + "\n\nPersonal trading history: " + json.dumps(trading_history, ensure_ascii=False, default=str)
                    + "\n\n" + build_portfolio_context(price_lookup)
                )
                with st.spinner("Preparing portfolio risk and holding review..."):
                    review = call_provider("Groq", api_key, "openai/gpt-oss-120b", prompt, timeout=60)
                st.session_state["personal_intelligence_portfolio_review"] = review
            except Exception as exc:
                st.error(f"Portfolio review failed: {type(exc).__name__}: {exc}")
    if st.session_state.get("personal_intelligence_portfolio_review"):
        st.markdown("#### AI Portfolio Review")
        st.markdown(st.session_state["personal_intelligence_portfolio_review"])

    st.markdown("#### Personal trading history")
    trade_history = intel.personal_trading_summary()
    t1, t2, t3, t4 = st.columns(4)
    t1.metric("Closed Sell Events", trade_history["closed_sell_events"])
    t2.metric("Realised P/L (BDT)", f"{trade_history['total_realized_pl_bdt']:,.2f}")
    t3.metric("Historical Win Rate", "—" if trade_history["directional_win_rate_pct"] is None else f"{trade_history['directional_win_rate_pct']:.1f}%")
    t4.metric("Average Holding Days", "—" if trade_history["average_holding_days"] is None else f"{trade_history['average_holding_days']:.1f}")
    st.caption(f"Based on {trade_history['buy_transactions']} buy and {trade_history['sell_transactions']} sell transactions. {trade_history['unmatched_sell_events']} unmatched sell events excluded. {trade_history['method']}")
    if trade_history["by_symbol"]:
        st.dataframe(pd.DataFrame([
            {"Symbol": symbol, **values}
            for symbol, values in trade_history["by_symbol"].items()
        ]), use_container_width=True, hide_index=True)

with tabs[1]:
    st.subheader("Record an investment view")
    st.caption("Record the evidence, reference price and risk levels at the time of the decision. This creates an auditable prediction that can later be evaluated.")
    with st.form("recommendation_form"):
        c1, c2, c3 = st.columns(3)
        symbol = c1.text_input("DSE Symbol", placeholder="e.g. SQURPHARMA").strip().upper()
        strategy = c2.selectbox("Strategy", ["SHORT_TERM", "LONG_TERM"])
        stance = c3.selectbox("Assessment", ["BUY", "HOLD", "WATCH", "AVOID", "REDUCE", "SELL"])
        c4, c5, c6 = st.columns(3)
        horizon = c4.number_input("Evaluation Horizon (Trading Sessions)", min_value=1, max_value=500, value=int(profile.get("short_horizon", 10)) if strategy == "SHORT_TERM" else int(profile.get("long_horizon", 180)))
        reference_price = c5.number_input("Reference Price (BDT)", min_value=0.0, value=0.0, step=0.1, help="Use the verified market price at the time of the recommendation.")
        confidence = c6.slider("Confidence (%)", 0, 100, 50)
        c7, c8, c9, c10 = st.columns(4)
        entry_low = c7.number_input("Entry Range Low", min_value=0.0, value=0.0, step=0.1)
        entry_high = c8.number_input("Entry Range High", min_value=0.0, value=0.0, step=0.1)
        target = c9.number_input("Target Price", min_value=0.0, value=0.0, step=0.1)
        invalidation = c10.number_input("Invalidation / Risk Price", min_value=0.0, value=0.0, step=0.1)
        thesis = st.text_area("Thesis & Supporting Evidence", max_chars=4000)
        risks = st.text_area("Key Risks / Missing Information", max_chars=4000)
        model_name = st.text_input("Model / Analyst", value="Manual / Rule-based")
        data_asof = st.text_input("Market Data As-Of (YYYY-MM-DD)", value=date.today().isoformat())
        submitted = st.form_submit_button("Save Recommendation", type="primary")
        if submitted:
            if not symbol:
                st.error("Enter a valid DSE symbol.")
            elif reference_price <= 0:
                st.error("A verified reference price is required to measure future performance.")
            elif entry_high and entry_low and entry_high < entry_low:
                st.error("Entry range high must be greater than or equal to entry range low.")
            else:
                try:
                    rid = intel.record_recommendation({
                        "symbol": symbol, "strategy": strategy, "stance": stance,
                        "horizon_sessions": horizon, "reference_price": reference_price,
                        "entry_low": entry_low or None, "entry_high": entry_high or None,
                        "target_price": target or None, "invalidation_price": invalidation or None,
                        "confidence": confidence, "thesis": thesis, "risks": risks,
                        "model_name": model_name, "data_asof": data_asof,
                    })
                    st.success(f"Recommendation saved to the journal (ID {rid}).")
                except Exception as exc:
                    st.error(f"Could not save recommendation: {type(exc).__name__}: {exc}")

    records = intel.list_recommendations()
    st.markdown("#### Recommendation history")
    if records:
        display = [{k: r.get(k) for k in ["id","created_at","symbol","strategy","stance","horizon_sessions","reference_price","target_price","invalidation_price","confidence","model_name","status"]} for r in records]
        st.dataframe(pd.DataFrame(display), use_container_width=True, hide_index=True)
    else:
        st.info("No recommendations recorded yet.")

with tabs[2]:
    st.subheader("Historical learning and model scorecard")
    st.caption("The evaluator uses trading-session observations, not calendar-day approximations. It tests 5/10/20/30/60/90/120/180/250-session horizons. Incomplete horizons remain pending. Past results do not guarantee future performance. Sharpe-style figures are sample-based estimates, not audited portfolio statistics.")
    records = intel.list_recommendations()
    if st.button("Evaluate Due Recommendations", type="primary", disabled=not records):
        done, pending, errors = 0, 0, []
        benchmark_history, benchmark_error = get_history("DSEX", days=900)
        if benchmark_error or benchmark_history is None or benchmark_history.empty:
            benchmark_history = None
        progress = st.progress(0)
        for idx, rec in enumerate(records):
            try:
                hist, err = get_history(rec["symbol"], days=900)
                if err:
                    pending += 1
                else:
                    for horizon in (5, 10, 20, 30, 60, 90, 120, 180, 250):
                        result = intel.evaluate_recommendation(rec, hist, horizon_sessions=horizon, benchmark_history=benchmark_history)
                        if result.get("status") == "EVALUATED":
                            intel.persist_outcome(rec["id"], horizon, result)
                            done += 1
                        else:
                            pending += 1
            except Exception as exc:
                errors.append(f"{rec['symbol']}: {type(exc).__name__}")
            progress.progress((idx + 1) / max(1, len(records)))
        st.success(f"Evaluation complete: {done} horizon results evaluated, {pending} pending.")
        if benchmark_history is None:
            st.info("DSEX benchmark history unavailable. Stock returns and drawdown are still measured; benchmark-relative metrics remain blank.")
        if errors:
            st.warning("Some symbols could not be evaluated: " + "; ".join(errors[:10]))
    outcomes = intel.outcome_summary()
    if outcomes:
        frame = pd.DataFrame(outcomes)
        frame["positive_return_rate_pct"] = (frame["positive_count"] / frame["evaluated"] * 100).round(1)
        frame["directional_accuracy_pct"] = (
            frame["correct_count"] / frame["scored_count"].replace(0, np.nan) * 100
        ).round(1)
        frame = frame.rename(columns={
            "strategy":"Strategy", "model_name":"Model", "horizon_sessions":"Horizon (Sessions)",
            "evaluated":"Evaluated", "scored_count":"Directional Calls Scored",
            "avg_return":"Average Return (%)",
            "avg_benchmark_return":"Average DSEX Return (%)", "avg_excess_return":"Average Excess Return (%)",
            "avg_max_drawdown":"Average Max Drawdown (%)",
            "avg_annualized_volatility":"Annualised Volatility (%)",
            "avg_sharpe_ratio":"Average Sharpe Proxy",
            "positive_return_rate_pct":"Positive Return Rate (%)",
            "directional_accuracy_pct":"Directional Accuracy (%)"
        })
        st.dataframe(frame, use_container_width=True, hide_index=True)
        st.caption("Metrics include average stock return, DSEX return where available, excess return, maximum drawdown, annualised volatility and a Sharpe-style proxy. Results are descriptive; they are not calibrated forecasts.")
        st.markdown("#### Historical market-pattern learning")
        patterns = intel.historical_pattern_insights()
        if patterns:
            pattern_frame = pd.DataFrame(patterns)
            st.dataframe(pattern_frame, use_container_width=True, hide_index=True)
            st.caption("Descriptive historical associations from your own recorded recommendations and stored evidence. Small samples, selection bias and changing market regimes can make these patterns unreliable.")
        else:
            st.info("Pattern insights will appear after saved recommendations with technical/fundamental evidence have completed forward evaluation.")
    else:
        st.info("No completed forward horizons yet. Save recommendations and evaluate them after sufficient DSE trading sessions.")

with tabs[3]:
    st.subheader("Bangladesh economic intelligence")
    st.caption("Add source-stamped observations from Bangladesh Bank, BBS, Bangladesh Export Promotion Bureau or other authoritative sources. This workspace does not present manually entered values as live feeds.")
    with st.form("economic_observation_form"):
        c1, c2, c3 = st.columns(3)
        indicator = c1.selectbox("Indicator", ["Policy Rate","Inflation","USD/BDT Exchange Rate","Foreign Exchange Reserves","Remittance","Export Earnings","Import Payments","GDP Growth","Other"])
        value = c2.text_input("Reported Value", placeholder="e.g. 9.75")
        unit = c3.text_input("Unit", placeholder="% / BDT / USD billion")
        c4, c5 = st.columns(2)
        period = c4.text_input("Reference Period", placeholder="e.g. Dec 2026")
        observed = c5.date_input("Publication / Observation Date", value=date.today())
        source = st.text_input("Source Organisation", placeholder="e.g. Bangladesh Bank / BBS")
        source_url = st.text_input("Source URL (optional)")
        notes = st.text_area("Notes and DSE relevance", max_chars=2000)
        if st.form_submit_button("Save Economic Observation"):
            try:
                intel.save_economic_observation({"indicator":indicator,"value":value,"unit":unit,"period":period,"source":source,"source_url":source_url,"observed_on":observed.isoformat(),"notes":notes})
                st.success("Source-stamped economic observation saved.")
            except Exception as exc:
                st.error(str(exc))
    st.markdown("#### Official Bangladesh macro-data sources")
    st.markdown(
        "- [Bangladesh Bank Open Data Initiative — Monthly Economic Trends and downloadable Excel](https://www.bb.org.bd/en/index.php/econdata)\n"
        "- [Bangladesh Bank inflation statistics](https://www.bb.org.bd/en/index.php/econdata/inflation)\n"
        "- [USD/BDT exchange rates](https://www.bb.org.bd/en/index.php/econdata/exchangerate)\n"
        "- [Foreign exchange reserves](https://www.bb.org.bd/en/index.php/econdata/intreserve)\n"
        "- [Remittance inflows](https://www.bb.org.bd/en/index.php/econdata/wageremitance)\n"
        "- [Interest rates](https://www.bb.org.bd/en/index.php/econdata/intrate)\n"
        "- [Export receipts data](https://www.bb.org.bd/en/index.php/econdata/exprtindex)\n"
        "- [Import payments data](https://www.bb.org.bd/en/index.php/econdata/imprtindex)\n"
        "- [Bangladesh Bank National Summary Data Page (IMF SDDS)](https://www.bb.org.bd/econdata/nsdp/nsdp_bb.php)\n"
        "- [Bangladesh Bureau of Statistics](https://bbs.gov.bd/)"
    )
    st.caption("Official Bangladesh Bank pages are fetched directly on demand and cached for one hour. Published periods may lag the fetch time; source status and page dates remain visible.")
    if st.button("Refresh Official Bangladesh Bank Data"):
        load_official_macro_data.clear()
    with st.spinner("Loading official Bangladesh Bank macro tables..."):
        official_macro = load_official_macro_data()
    for source_name, source_result in official_macro.items():
        with st.expander(f"{source_name} — {source_result['status']}", expanded=(source_name in ["Inflation", "USD/BDT Exchange Rate"])):
            st.caption(f"Source: {source_result['url']} · Retrieved: {source_result['fetched_at']} · Tables detected: {source_result.get('tables_found', 0)}")
            if source_result["status"] == "LIVE_SOURCE":
                st.dataframe(source_result["table"], use_container_width=True, hide_index=True)
            else:
                st.warning(f"Official page unavailable: {source_result.get('error', 'Unknown retrieval error')}")
    st.caption("Live retrieval means the official webpage was fetched successfully; it does not mean every indicator is updated daily or represents an intraday market quote.")
    template = pd.DataFrame(columns=["indicator","value","unit","period","source","source_url","observed_on","notes"])
    st.download_button("Download Macro Import CSV Template", template.to_csv(index=False).encode("utf-8"),
                       file_name="invest_ai_macro_import_template.csv", mime="text/csv")
    uploaded_macro = st.file_uploader("Import source-checked macro observations (CSV)", type=["csv"], key="macro_csv_upload")
    if uploaded_macro is not None and st.button("Import Macro CSV", type="primary"):
        try:
            import_frame = pd.read_csv(uploaded_macro).fillna("")
            required_columns = set(template.columns)
            if not required_columns.issubset(set(import_frame.columns)):
                st.error("CSV must contain: " + ", ".join(template.columns))
            else:
                imported, skipped = 0, 0
                for row in import_frame.to_dict("records"):
                    try:
                        intel.save_economic_observation(row)
                        imported += 1
                    except Exception:
                        skipped += 1
                st.success(f"Imported {imported} observations; skipped {skipped} invalid rows.")
        except Exception as exc:
            st.error(f"Could not import CSV: {type(exc).__name__}: {exc}")
    observations = intel.list_economic_observations()
    if observations:
        st.markdown("#### Observation timeline")
        observations_frame = pd.DataFrame(observations)
        st.dataframe(observations_frame, use_container_width=True, hide_index=True)
        chart_frame = observations_frame.copy()
        chart_frame["value_numeric"] = pd.to_numeric(
            chart_frame["value"].astype(str).str.replace(",", "", regex=False).str.replace("%", "", regex=False),
            errors="coerce",
        )
        chart_frame["observed_on"] = pd.to_datetime(chart_frame["observed_on"], errors="coerce")
        chart_indicators = sorted(chart_frame["indicator"].dropna().astype(str).unique().tolist())
        if chart_indicators:
            selected_indicator = st.selectbox("Macro Trend Indicator", chart_indicators)
            trend = chart_frame[chart_frame["indicator"].eq(selected_indicator)].dropna(subset=["observed_on", "value_numeric"]).sort_values("observed_on")
            if not trend.empty:
                st.line_chart(trend.set_index("observed_on")["value_numeric"])
                st.caption("Trend chart uses only observations saved in this workspace; mixed units or inconsistent definitions should not be compared.")
        latest = observations[0]
        st.markdown("#### Possible DSE transmission channels")
        st.caption(f"Scenario prompts based on {latest['indicator']} ({latest['value']} {latest['unit'] or ''}), period {latest['period'] or 'not specified'}. These are qualitative channels, not measured causal impacts.")
        for prompt in intel.economic_sector_implications(latest["indicator"], latest["value"]):
            st.markdown(f"- {prompt}")
    else:
        st.info("No economic observations saved. Add verified data with its source and reference period before using it in investment analysis.")


with tabs[4]:
    st.subheader("Portfolio-aware AI assistant")
    st.caption("Ask about your DSE holdings, stock research, risk, Bangladesh banking/RMG sectors or macroeconomic concepts. AI answers are constrained to the context supplied and must not be treated as guaranteed forecasts.")
    question = st.text_area("Your question", placeholder="Example: Review my portfolio concentration and explain which macro risks I should monitor.", height=120, key="personal_intelligence_question")
    if st.button("Ask AI Assistant", type="primary", disabled=not question.strip()):
        api_key = ""
        try:
            api_key = str(st.secrets.get("GROQ_API_KEY", "") or "").strip()
        except Exception:
            pass
        import os
        api_key = api_key or os.getenv("GROQ_API_KEY", "").strip()
        if not api_key:
            st.warning("GROQ_API_KEY is not configured. The portfolio, journal and deterministic research tools remain available; configure the key in Streamlit Secrets to enable this AI chat.")
        else:
            try:
                from ai_context import enrich_prompt
                from stock_helpers import call_provider
                prices, market_status, market_info, feed_error = get_market_snapshot()
                lookup = {}
                if not prices.empty and "price_source" in prices:
                    trusted = prices[prices["price_source"].eq("Current trade feed")]
                    lookup = dict(zip(trusted["symbol"], trusted["ltp"]))
                portfolio_context = enrich_prompt(question, lookup)
                mandate_context = json.dumps(intel.load_profile(), ensure_ascii=False)
                trading_history_context = json.dumps(intel.personal_trading_summary(), ensure_ascii=False, default=str)
                pattern_context = json.dumps(intel.historical_pattern_insights(), ensure_ascii=False, default=str)
                macro_rows = intel.list_economic_observations(limit=20)
                macro_context = json.dumps(macro_rows, ensure_ascii=False, default=str)
                official_macro_context = json.dumps(build_official_macro_context(), ensure_ascii=False, default=str)
                prompt = (
                    "You are the user's cautious Bangladesh DSE investment research assistant. "
                    "Use the supplied portfolio and source-stamped macro observations. Never invent live prices, "
                    "company disclosures, interest rates, inflation, FX values, news, targets or catalysts. "
                    "Distinguish facts, assumptions and missing information. If current data is unavailable or stale, "
                    "say so. Explain buy/hold/watch/avoid considerations, entry/target/risk only as scenarios, "
                    "and never promise returns. This is decision support, not a personalised regulated financial service.\n\n"
                    + portfolio_context + "\n\nSaved investment mandate: " + mandate_context
                    + "\n\nPersonal trading history and realised outcomes: " + trading_history_context
            + "\n\nHistorical evidence-pattern summaries (descriptive, sample-limited): " + pattern_context
                    + "\n\nHistorical evidence-pattern summaries (descriptive, sample-limited): " + pattern_context
                    + "\n\nMarket status: " + str(market_status)
                    + "\nMarket feed error: " + str(feed_error)
                    + "\nSource-stamped economic observations (may be manually entered): " + macro_context
                    + "\n\nLatest fetched Bangladesh Bank source tables: " + official_macro_context
                )
                with st.spinner("Reviewing your portfolio context and question..."):
                    answer = call_provider("Groq", api_key, "openai/gpt-oss-120b", prompt, timeout=60)
                st.session_state["personal_intelligence_answer"] = answer
                st.session_state["personal_intelligence_answer_for"] = question
            except Exception as exc:
                st.error(f"AI provider request failed: {type(exc).__name__}: {exc}")
    if st.session_state.get("personal_intelligence_answer"):
        st.markdown("#### AI response")
        st.markdown(st.session_state["personal_intelligence_answer"])
        st.caption("Provider: Groq · openai/gpt-oss-120b. Verify material facts against DSE issuer disclosures and official Bangladesh Bank/BBS publications.")

    st.divider()
    st.subheader("Five-model independent review")
    st.caption("Runs only providers for which you have supplied API keys. Provider errors and missing keys are shown honestly; no synthetic answers are substituted. Provider API keys and billing are separate from ChatGPT/Claude web subscriptions. Third-party API usage may incur charges under your provider account. Portfolio and trading-history context is sent to the selected provider when you run an AI review.")
    if st.button("Run AI Model Comparison", type="primary", disabled=not question.strip()):
        import os
        from stock_helpers import call_provider
        provider_specs = [
            ("ChatGPT", "openai", "OPENAI_API_KEY", "gpt-6-luna", "OPENAI_MODEL"),
            ("Claude", "anthropic", "ANTHROPIC_API_KEY", "claude-haiku-5-5", "ANTHROPIC_MODEL"),
            ("Grok", "xai", "XAI_API_KEY", "grok-4.7", "XAI_MODEL"),
            ("DeepSeek", "deepseek", "DEEPSEEK_API_KEY", "deepseek-v4-flash", "DEEPSEEK_MODEL"),
            ("Gemini", "gemini", "GEMINI_API_KEY", "gemini-3.8-flash", "GEMINI_MODEL"),
        ]
        macro_rows = intel.list_economic_observations(limit=20)
        official_macro_context = json.dumps(build_official_macro_context(), ensure_ascii=False, default=str)
        prices, market_status, _, feed_error = get_market_snapshot()
        trusted_lookup = {}
        if not prices.empty and "price_source" in prices:
            trusted = prices[prices["price_source"].eq("Current trade feed")]
            trusted_lookup = dict(zip(trusted["symbol"], trusted["ltp"]))
        from ai_context import enrich_prompt
        context = enrich_prompt(question, trusted_lookup)
        mandate_context = json.dumps(intel.load_profile(), ensure_ascii=False)
        trading_history_context = json.dumps(intel.personal_trading_summary(), ensure_ascii=False, default=str)
        pattern_context = json.dumps(intel.historical_pattern_insights(), ensure_ascii=False, default=str)
        compare_prompt = (
            "You are an independent Bangladesh DSE investment research analyst. Use only supplied context. "
            "Separate verified facts, assumptions and unknowns. Explain short-term and long-term perspectives, "
            "buy/hold/watch/avoid factors, valuation or risk only where evidence exists. Never invent live data, "
            "news, company disclosures, catalysts, entry levels or targets. If evidence is insufficient, say so. "
            "Do not guarantee returns or present this as a trade instruction.\n\n"
            + context + "\n\nSaved investment mandate: " + mandate_context
            + "\n\nPersonal trading history and realised outcomes: " + trading_history_context
            + "\n\nMarket status: " + str(market_status)
            + "\nMarket feed issue: " + str(feed_error)
            + "\nSource-stamped macro observations: " + json.dumps(macro_rows, ensure_ascii=False, default=str)
            + "\nLatest fetched Bangladesh Bank source tables: " + official_macro_context
        )
        results = {}
        progress = st.progress(0)
        for idx, (label, provider, key_name, default_model, model_name_key) in enumerate(provider_specs):
            try:
                api_key = str(st.secrets.get(key_name, "") or "").strip()
            except Exception:
                api_key = ""
            api_key = api_key or os.getenv(key_name, "").strip()
            try:
                model = str(st.secrets.get(model_name_key, default_model) or default_model).strip()
            except Exception:
                model = os.getenv(model_name_key, default_model).strip()
            if not api_key:
                results[label] = {"status": "NOT CONFIGURED", "text": "API key not configured."}
            else:
                try:
                    answer = call_provider(provider, api_key, model, compare_prompt, timeout=75)
                    results[label] = {"status": "SUCCESS", "model": model, "text": answer}
                except Exception as exc:
                    results[label] = {"status": "FAILED", "model": model,
                                      "text": f"{type(exc).__name__}: {exc}"}
            progress.progress((idx + 1) / len(provider_specs))
        progress.empty()
        st.session_state["personal_intelligence_model_comparison"] = results
        # ChatGPT provides the requested synthesis only when its own provider call succeeded.
        openai_result = results.get("ChatGPT", {})
        if openai_result.get("status") == "SUCCESS":
            try:
                key = str(st.secrets.get("OPENAI_API_KEY", "") or "").strip() or os.getenv("OPENAI_API_KEY", "").strip()
                model = str(st.secrets.get("OPENAI_MODEL", "gpt-6-luna") or "gpt-6-luna").strip()
                synthesis_prompt = (
                    "You are the final synthesis analyst. Compare these independent model responses. "
                    "Identify consensus, disagreement, unsupported claims and data gaps. Give a cautious final research verdict "
                    "for short and long horizons. Do not fabricate missing evidence or convert consensus into a guaranteed trade signal.\n\n"
                    + json.dumps(results, ensure_ascii=False)
                )
                results["ChatGPT Final Verdict"] = {
                    "status": "SUCCESS",
                    "text": call_provider("openai", key, model, synthesis_prompt, timeout=75),
                    "model": model,
                }
                st.session_state["personal_intelligence_model_comparison"] = results
            except Exception as exc:
                results["ChatGPT Final Verdict"] = {"status": "FAILED", "text": f"{type(exc).__name__}: {exc}"}
                st.session_state["personal_intelligence_model_comparison"] = results
        else:
            results["ChatGPT Final Verdict"] = {
                "status": "NOT AVAILABLE",
                "text": "Configure OPENAI_API_KEY and obtain a successful ChatGPT response to enable the final synthesis.",
            }
            st.session_state["personal_intelligence_model_comparison"] = results
    model_results = st.session_state.get("personal_intelligence_model_comparison", {})
    if model_results:
        for label, result in model_results.items():
            with st.expander(f"{label} — {result.get('status', 'UNKNOWN')}", expanded=(label == "ChatGPT Final Verdict")):
                if result.get("model"):
                    st.caption(f"Model: {result['model']}")
                st.markdown(result.get("text", ""))


with tabs[5]:
    st.subheader("Multi-stock research comparison")
    st.caption("Compare up to five DSE symbols using the app's existing technical and fundamental scoring engines. Missing fundamentals are shown as missing, not scored as zero.")
    prices, _, _, compare_feed_error = get_market_snapshot()
    eligible = []
    if not prices.empty and "price_source" in prices:
        eligible = sorted(prices.loc[prices["price_source"].eq("Current trade feed"), "symbol"].dropna().astype(str).unique().tolist())
    if compare_feed_error:
        st.warning(f"Market feed status: {compare_feed_error}")
    if not eligible:
        st.info("No current-trade-feed symbols are available. Comparison is disabled rather than using unverified fallback prices.")
    else:
        selected = st.multiselect("Select up to five stocks", eligible, key="intelligence_compare_symbols")
        if len(selected) > 5:
            st.warning("Select no more than five stocks for a comparison.")
        if st.button("Compare Selected Stocks", type="primary", disabled=not selected or len(selected) > 5):
            from common import bd_functions
            from advisor_engine import extract_fundamentals, score_long_term, score_short_term
            fns, import_error = bd_functions()
            if import_error:
                st.error(f"BDShare unavailable: {import_error}")
            else:
                pe_data = None
                pe_error = None
                try:
                    pe_data = fns["get_latest_pe"]()
                except Exception as exc:
                    pe_error = f"{type(exc).__name__}: {exc}"
                rows, failures = [], []
                progress = st.progress(0)
                for idx, sym in enumerate(selected):
                    hist, hist_error = get_history(sym, days=550)
                    tech = score_short_term(hist) if hist is not None and not hist.empty else None
                    try:
                        details = fns["get_company_details"](sym)
                    except Exception as exc:
                        details = None
                        failures.append(f"{sym} fundamentals: {type(exc).__name__}")
                    fundamentals = extract_fundamentals(details, pe_data, sym)
                    fundamental = score_long_term(fundamentals)
                    latest_date = str(hist["date"].iloc[-1].date()) if hist is not None and not hist.empty and "date" in hist else "Unavailable"
                    price_row = prices[prices["symbol"].astype(str).str.upper().eq(sym)].tail(1)
                    ltp = float(price_row["ltp"].iloc[0]) if not price_row.empty and pd.notna(price_row["ltp"].iloc[0]) else None
                    rows.append({
                        "Symbol": sym, "Current Feed LTP": ltp, "History As-Of": latest_date,
                        "Technical Score": tech.get("score") if tech else None,
                        "Technical Signal": tech.get("action") if tech else "Insufficient history",
                        "Fundamental Score": fundamental.get("score"),
                        "Fundamental Coverage %": fundamental.get("coverage"),
                        "Fundamental Rating": fundamental.get("rating"),
                        "Missing Fields": ", ".join(fundamental.get("missing", [])),
                        "History Error": hist_error or "",
                    })
                    progress.progress((idx + 1) / len(selected))
                progress.empty()
                st.session_state["intelligence_comparison_rows"] = rows
                st.session_state["intelligence_comparison_failures"] = failures
                st.session_state["intelligence_comparison_pe_error"] = pe_error
        comparison = st.session_state.get("intelligence_comparison_rows", [])
        if comparison:
            frame = pd.DataFrame(comparison)
            st.dataframe(frame, use_container_width=True, hide_index=True)
            st.caption("Technical and fundamental scores are separate signals. Fundamental coverage below 70% is not a reliable quality conclusion. LTP is shown only from the current trade feed.")
            prediction_strategy = st.selectbox("Strategy for saved model predictions", ["SHORT_TERM", "LONG_TERM"], key="comparison_prediction_strategy")
            if prediction_strategy == "SHORT_TERM":
                prediction_horizons = [5, 10, 20, 30, 60]
                default_prediction_horizon = int(intel.load_profile().get("short_horizon", 10))
            else:
                prediction_horizons = [60, 90, 120, 180, 250]
                default_prediction_horizon = int(intel.load_profile().get("long_horizon", 180))
            prediction_horizon = st.selectbox(
                "Primary strategy horizon (trading sessions)", prediction_horizons,
                index=prediction_horizons.index(default_prediction_horizon) if default_prediction_horizon in prediction_horizons else 1,
            )
            if st.session_state.get("intelligence_comparison_pe_error"):
                st.warning("P/E provider unavailable: " + st.session_state["intelligence_comparison_pe_error"])
            if st.session_state.get("intelligence_comparison_failures"):
                st.warning("; ".join(st.session_state["intelligence_comparison_failures"]))
            if st.button("Run Five-Model Stock Prediction", type="primary"):
                import os
                from stock_helpers import call_provider
                provider_specs = [
                    ("ChatGPT", "openai", "OPENAI_API_KEY", "gpt-6-luna", "OPENAI_MODEL"),
                    ("Claude", "anthropic", "ANTHROPIC_API_KEY", "claude-haiku-5-5", "ANTHROPIC_MODEL"),
                    ("Grok", "xai", "XAI_API_KEY", "grok-4.7", "XAI_MODEL"),
                    ("DeepSeek", "deepseek", "DEEPSEEK_API_KEY", "deepseek-flash", "DEEPSEEK_MODEL"),
                    ("Gemini", "gemini", "GEMINI_API_KEY", "gemini-3.8-flash", "GEMINI_MODEL"),
                ]
                prompt = (
                    "You are ranking only the supplied Bangladesh DSE symbols. Use only this table. "
                    "Separate short-term technical and long-term fundamental evidence. Missing values are unknown, not zero. "
                    "Do not invent news, catalysts, disclosures, fair values, prices or targets. "
                    "Return valid JSON only, with this exact structure: "
                    '{"predictions":[{"symbol":"EXACT_SYMBOL_FROM_TABLE","rank":1,"stance":"BUY|HOLD|WATCH|AVOID|REDUCE|SELL","reason":"brief evidence-based reason"}]}. '
                    "Include only symbols in the supplied table; rank all selected symbols from strongest research case to weakest. "
                    "This is a research ranking, not an instruction to trade.\n\n"
                    + "\n\nSaved investment mandate: " + json.dumps(intel.load_profile(), ensure_ascii=False)
                    + "\n\nPersonal trading history: " + json.dumps(intel.personal_trading_summary(), ensure_ascii=False, default=str)
                    + "\n\nHistorical evidence-pattern summaries: " + json.dumps(intel.historical_pattern_insights(), ensure_ascii=False, default=str)
                    + "\n\n" + frame.to_json(orient="records", force_ascii=False)
                )
                results, prediction_rows = {}, []
                progress = st.progress(0)
                for idx, (label, provider, key_name, default_model, model_key) in enumerate(provider_specs):
                    try:
                        api_key = str(st.secrets.get(key_name, "") or "").strip()
                    except Exception:
                        api_key = ""
                    api_key = api_key or os.getenv(key_name, "").strip()
                    try:
                        model = str(st.secrets.get(model_key, default_model) or default_model).strip()
                    except Exception:
                        model = os.getenv(model_key, default_model).strip()
                    if not api_key:
                        results[label] = {"status": "NOT CONFIGURED", "text": "API key not configured."}
                    else:
                        try:
                            answer = call_provider(provider, api_key, model, prompt, timeout=90)
                            parsed = intel.extract_structured_predictions(answer, selected)
                            results[label] = {"status": "SUCCESS", "model": model, "text": answer,
                                              "parsed_predictions": len(parsed)}
                            for item in parsed:
                                prediction_rows.append({
                                    "model": f"{label} ({model})", "rank": item["rank"],
                                    "symbol": item["symbol"], "remark": item["remark"]
                                })
                        except Exception as exc:
                            results[label] = {"status": "FAILED", "model": model,
                                              "text": f"{type(exc).__name__}: {exc}"}
                    progress.progress((idx + 1) / len(provider_specs))
                progress.empty()
                ledger_saved, ledger_errors = 0, []
                price_by_symbol = {
                    str(row["Symbol"]).upper(): row["Current Feed LTP"]
                    for _, row in frame.iterrows()
                }
                asof_by_symbol = {
                    str(row["Symbol"]).upper(): str(row["History As-Of"])
                    for _, row in frame.iterrows()
                }
                for item in prediction_rows:
                    symbol = item["symbol"]
                    price = price_by_symbol.get(symbol)
                    if price is None or pd.isna(price) or float(price) <= 0:
                        continue
                    try:
                        intel.record_recommendation({
                            "symbol": symbol, "strategy": prediction_strategy,
                            "stance": item["remark"].split(":", 1)[0].strip(),
                            "horizon_sessions": prediction_horizon,
                            "reference_price": float(price),
                            "confidence": None,
                            "thesis": item["remark"],
                            "model_name": item["model"],
                            "data_asof": asof_by_symbol.get(symbol, date.today().isoformat()),
                            "evidence": frame[frame["Symbol"].astype(str).str.upper().eq(symbol)].to_dict("records"),
                        })
                        ledger_saved += 1
                    except Exception as exc:
                        ledger_errors.append(f"{item['model']} {symbol}: {type(exc).__name__}")
                run_id = None
                if prediction_rows:
                    try:
                        run_id = db.save_ai_run(
                            models=", ".join(sorted({row["model"] for row in prediction_rows})),
                            rows_sent=len(prediction_rows),
                            note="Five-model structured stock comparison; symbols validated against selected universe.",
                        )
                        db.save_ai_predictions(date.today().isoformat(), prediction_rows, run_id=run_id)
                    except Exception as exc:
                        st.warning(f"Model outputs were generated but could not be saved to AI Accuracy history: {type(exc).__name__}: {exc}")
                results["Saved to AI Accuracy"] = {
                    "status": "SAVED" if run_id else "NO VALID PREDICTIONS",
                    "text": f"Saved {len(prediction_rows)} model-symbol predictions. Run ID: {run_id or 'not created'}. The AI Accuracy page will evaluate completed forward horizons."
                }
                results["Saved to Learning Ledger"] = {
                    "status": "SAVED" if ledger_saved else "NO VALID PRICES",
                    "text": f"Saved {ledger_saved} model recommendations to the personal learning ledger using {prediction_strategy}, {prediction_horizon} sessions. Recommendations without a verified current-feed LTP were skipped. Errors: {len(ledger_errors)}."
                }
                openai_result = results.get("ChatGPT", {})
                if openai_result.get("status") == "SUCCESS":
                    try:
                        key = str(st.secrets.get("OPENAI_API_KEY", "") or "").strip() or os.getenv("OPENAI_API_KEY", "").strip()
                        model = str(st.secrets.get("OPENAI_MODEL", "gpt-6-luna") or "gpt-6-luna").strip()
                        synthesis = (
                            "Compare these independent model outputs. Identify consensus, disagreement, unsupported claims "
                            "and data gaps. Give a cautious final shortlist for research, not trade instructions. "
                            "Do not invent evidence.\n\n" + json.dumps(results, ensure_ascii=False)
                        )
                        results["ChatGPT Final Verdict"] = {
                            "status": "SUCCESS", "model": model,
                            "text": call_provider("openai", key, model, synthesis, timeout=90)
                        }
                    except Exception as exc:
                        results["ChatGPT Final Verdict"] = {"status": "FAILED", "text": f"{type(exc).__name__}: {exc}"}
                else:
                    results["ChatGPT Final Verdict"] = {
                        "status": "NOT AVAILABLE",
                        "text": "Configure OPENAI_API_KEY and obtain a successful ChatGPT response to enable final synthesis."
                    }
                st.session_state["intelligence_comparison_ai"] = results
            if st.session_state.get("intelligence_comparison_ai"):
                st.markdown("#### AI Model Comparison")
                for label, result in st.session_state["intelligence_comparison_ai"].items():
                    with st.expander(f"{label} — {result.get('status', 'UNKNOWN')}", expanded=(label == "ChatGPT Final Verdict")):
                        if result.get("model"):
                            st.caption(f"Model: {result['model']}")
                        st.markdown(result.get("text", ""))

