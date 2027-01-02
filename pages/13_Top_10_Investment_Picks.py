"""Dated, simplified Top 10 DSE investment shortlist."""
from __future__ import annotations

import json
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from investment_scan import run_full_scan
from scan_store import (
    latest_scan,
    scan_history,
    save_explanations,
    latest_incomplete_scan_job,
)
from ai_explanations import explain_candidates

DHAKA = ZoneInfo("Asia/Dhaka")

st.set_page_config(
    page_title="Investment Ideas | INVEST-AI BD",
    page_icon="📊",
    layout="wide",
)
st.title("Investment Ideas")
st.caption("Top 10 balanced DSE research candidates · Developer: KIBRIA")


def format_date(value, include_time=False):
    if not value:
        return "Not available"
    try:
        stamp = pd.Timestamp(value)
        if stamp.tzinfo is None:
            stamp = stamp.tz_localize("UTC")
        stamp = stamp.tz_convert(DHAKA)
        return stamp.strftime("%d %b %Y, %I:%M %p") if include_time else stamp.strftime("%d %b %Y")
    except Exception:
        return str(value)


def load_latest():
    run, saved = latest_scan()
    if not run:
        return None
    counts = {}
    try:
        counts = json.loads(run.get("counts_json", "{}"))
    except Exception:
        pass
    eligible = saved[saved["eligible"].astype(bool)].copy() if not saved.empty and "eligible" in saved else pd.DataFrame()
    if not eligible.empty:
        eligible = eligible.sort_values(
            ["combined_score", "fundamental_coverage", "liquidity_score", "symbol"],
            ascending=[False, False, False, True],
        ).head(10)
        if "rank" not in eligible:
            eligible.insert(0, "rank", range(1, len(eligible) + 1))
    return {
        "run_id": run["run_id"],
        "ranked": eligible,
        "all_rows": saved,
        "counts": counts,
        "scan_at": run.get("scan_at"),
        "scoring_version": run.get("scoring_version"),
    }


def execute_scan(coverage, min_liquidity, scan_key=None):
    progress = st.progress(0.0)
    status = st.empty()
    try:
        with st.spinner("Reviewing the discovered DSE universe. This may take several minutes…"):
            result = run_full_scan(
                progress=progress,
                status=status,
                min_fundamental_coverage=coverage,
                min_liquidity_proxy=min_liquidity,
                scan_key=scan_key,
            )
        st.session_state["investment_scan_result"] = result
        st.session_state.pop("investment_ai_explanations", None)
        st.success(
            f"Scan completed · {result['counts'].get('eligible', 0)} eligible candidates · "
            f"{result['counts'].get('provider_failures', 0)} provider failures."
        )
    except Exception as exc:
        st.error(f"Scan stopped: {type(exc).__name__}: {exc}. You can resume an interrupted scan below.")
    finally:
        progress.empty()
        status.empty()


with st.expander("Scan settings", expanded=False):
    coverage = st.slider("Minimum fundamental coverage", 50, 100, 70, 5, format="%d%%")
    min_liquidity = st.number_input(
        "Minimum median daily value proxy (BDT)",
        min_value=0,
        step=100000,
        value=0,
        help="Uses median daily close × volume. This is a liquidity proxy, not verified exchange turnover.",
    )
    st.caption("The ranking is deterministic. AI may explain the evidence but does not change the numerical score.")

pending_job = latest_incomplete_scan_job()
if pending_job:
    st.warning(
        f"An interrupted scan can be resumed · Started {pending_job.get('created_at', 'unknown')}."
    )
    if st.button("Resume interrupted scan", use_container_width=True):
        execute_scan(coverage, min_liquidity, pending_job["scan_key"])

if st.button("Run latest DSE scan", type="primary", use_container_width=True):
    execute_scan(coverage, min_liquidity, uuid.uuid4().hex)

scan = st.session_state.get("investment_scan_result")
if scan is None:
    scan = load_latest()

if scan is None:
    st.info("No saved Top 10 scan is available yet. Run a DSE scan to create the first dated shortlist.")
    st.stop()

ranked = scan.get("ranked", pd.DataFrame())
all_rows = scan.get("all_rows", pd.DataFrame())
counts = scan.get("counts", {})

# Recover metadata for older saved runs without overwriting their original records.
recommendation_at = counts.get("recommendation_at") or scan.get("scan_at")
latest_market_date = counts.get("latest_market_data_date")
if not latest_market_date and not all_rows.empty and "history_date" in all_rows:
    dates = pd.to_datetime(all_rows["history_date"], errors="coerce").dropna()
    if not dates.empty:
        latest_market_date = dates.max().date().isoformat()

market_age = counts.get("market_data_age_days")
if market_age is None and latest_market_date:
    try:
        market_age = max(0, (datetime.now(DHAKA).date() - pd.Timestamp(latest_market_date).date()).days)
    except Exception:
        market_age = None

st.subheader("Recommendation date")
st.markdown(f"### {format_date(recommendation_at, include_time=True)}")
st.caption("This is the date and time this recommendation list was generated, not necessarily today's date.")

m1, m2, m3 = st.columns(3)
m1.metric("Latest market-data date", format_date(latest_market_date))
m2.metric(
    "Market data last updated",
    f"{market_age} day(s) ago" if market_age is not None else "Unknown",
)
m3.metric("DSE market status", str(counts.get("market_status") or "Not recorded"))

if market_age is None:
    st.warning("The market-data date could not be verified for this saved scan.")
elif market_age > 3:
    st.warning("Market data may be stale. Run a new scan before relying on these candidates.")

st.divider()
st.subheader("Top 10 balanced recommendations")
st.caption(
    "Combined research score: fundamentals 55% · technicals 30% · liquidity 15%. "
    "These are research candidates, not guaranteed buy signals."
)

if ranked is None or ranked.empty:
    st.warning("No stock passed all eligibility checks. The list is intentionally not padded with weaker or incomplete candidates.")
else:
    display_columns = [
        "rank", "symbol", "company", "price", "combined_score",
        "fundamental_score", "technical_score", "liquidity_score", "data_confidence",
    ]
    labels = {
        "rank": "Rank",
        "symbol": "Symbol",
        "company": "Company",
        "price": "Latest price (৳)",
        "combined_score": "Overall score",
        "fundamental_score": "Fundamental",
        "technical_score": "Technical",
        "liquidity_score": "Liquidity",
        "data_confidence": "Data confidence",
    }
    view = ranked[[c for c in display_columns if c in ranked.columns]].rename(columns=labels)
    st.dataframe(view, use_container_width=True, hide_index=True)
    st.download_button(
        "Download Top 10 CSV",
        ranked.to_csv(index=False).encode("utf-8-sig"),
        "invest_ai_bd_top10.csv",
        "text/csv",
    )

    st.subheader("Why each stock was selected")
    for _, row in ranked.iterrows():
        symbol = row.get("symbol", "Unknown")
        with st.expander(f"#{int(row.get('rank', 0))} · {symbol} · Score {row.get('combined_score', '—')}"):
            left, middle, right = st.columns(3)
            left.metric("Fundamental", f"{row.get('fundamental_score', '—')} / 100")
            middle.metric("Technical", f"{row.get('technical_score', '—')} / 100")
            right.metric("Liquidity", f"{row.get('liquidity_score', '—')} / 100")
            tech = row.get("technical", {}) or {}
            st.write(
                f"**Technical evidence:** RSI {tech.get('rsi', '—')} · "
                f"20-session return {tech.get('return_20', '—')}% · "
                f"volume ratio {tech.get('volume_ratio', '—')}x."
            )
            st.write(
                "**Liquidity evidence:** Median daily close × volume proxy = "
                f"{row.get('median_value_bdt_proxy', '—')} BDT. This is not verified exchange turnover."
            )
            st.write(f"**Price source:** {row.get('price_source', 'Unknown')}")
            st.write(f"**Data confidence:** {row.get('data_confidence', 'Unknown')}")
            missing = row.get("missing_fundamentals", [])
            st.write("**Missing fundamental fields:** " + (", ".join(missing) if missing else "None identified"))

    if st.button("Generate AI explanations for these 10", use_container_width=True):
        with st.spinner("Preparing evidence-constrained explanations…"):
            ai = explain_candidates(ranked.to_dict("records"), scan.get("run_id", ""))
        st.session_state["investment_ai_explanations"] = ai
        try:
            save_explanations(scan.get("run_id", ""), ai.get("provider", "Unknown"), ai.get("explanations", []))
        except Exception as exc:
            st.warning(f"AI text could not be saved: {type(exc).__name__}")

    ai = st.session_state.get("investment_ai_explanations")
    if ai:
        st.subheader("AI research notes")
        st.caption(f"Provider: {ai.get('provider', 'Unknown')} · Numerical ranking is unchanged.")
        if ai.get("warning"):
            st.warning(ai["warning"])
        for item in ai.get("explanations", []):
            with st.expander(f"{item.get('symbol', 'Stock')} · Research thesis"):
                st.write(item.get("thesis", ""))
                for heading, key in [
                    ("Supporting evidence", "supporting_evidence"),
                    ("Risks", "risks"),
                    ("Missing information", "missing_information"),
                    ("What would invalidate this thesis", "thesis_invalidation_conditions"),
                ]:
                    st.markdown(f"**{heading}**")
                    for value in item.get(key, []):
                        st.write("•", value)
                st.caption(item.get("horizon_note", ""))

with st.expander("Scan coverage and audit trail"):
    st.write(
        f"Discovered: {counts.get('discovered', 0):,} · "
        f"Processed: {counts.get('history_and_fundamental_processed', 0):,} · "
        f"Eligible: {counts.get('eligible', 0):,} · "
        f"Provider failures: {counts.get('provider_failures', 0):,}"
    )
    st.caption(
        f"Universe: {counts.get('universe_source', 'Not recorded')} · "
        f"Scoring version: {scan.get('scoring_version', 'Not recorded')}"
    )
    if not all_rows.empty:
        st.dataframe(all_rows, use_container_width=True, hide_index=True)
        st.download_button(
            "Download full scan audit CSV",
            all_rows.to_csv(index=False).encode("utf-8-sig"),
            "invest_ai_bd_full_scan_audit.csv",
            "text/csv",
        )

with st.expander("Previous recommendation runs"):
    previous = scan_history(20)
    if previous:
        st.dataframe(pd.DataFrame(previous), use_container_width=True, hide_index=True)
    else:
        st.info("No previous scans.")

st.caption(
    "Scores are research screens, not validated forecasts. Check disclosures, reporting periods, "
    "provider units and execution liquidity before acting. Never treat fallback or stale prices as live."
)
