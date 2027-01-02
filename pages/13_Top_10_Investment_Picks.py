"""Top 10 DSE investment research shortlist."""
from __future__ import annotations
from datetime import date
import json
import uuid
import pandas as pd
import streamlit as st
from navigation import render_page_header
from investment_scan import run_full_scan
from scan_store import latest_scan, scan_history, save_explanations, latest_incomplete_scan_job
from ai_explanations import explain_candidates
import intelligence_engine as intel

st.set_page_config(page_title="Top 10 Investment Picks | INVEST-AI BD",page_icon="🏆",layout="wide")

render_page_header()
intel.init_intelligence_schema()
st.title("🏆 Investment Intelligence")
st.caption("Three independent research lists plus a coverage-controlled combined shortlist. Deterministic calculations rank stocks; AI explains evidence only.")

with st.expander("Scan configuration", expanded=False):
    st.subheader("Scan configuration")
    coverage=st.slider("Minimum fundamental coverage (%)",50,100,70,5)
    min_liquidity=st.number_input("Minimum median daily value proxy (BDT)",min_value=0,step=100000,value=0,
        help="Median daily close × volume proxy. This is not provider-reported exchange turnover.")
    st.caption("Sequential provider requests reduce upstream load. Full scan time depends on DSE universe size and BDShare response time.")

def execute_scan(scan_key=None):
    progress=st.progress(0.0); status=st.empty()
    try:
        with st.spinner("Scanning the discovered trading-code/current-feed universe…"):
            scan=run_full_scan(progress=progress,status=status,min_fundamental_coverage=coverage,
                               min_liquidity_proxy=min_liquidity,scan_key=scan_key)
        st.session_state["investment_scan_result"]=scan
        st.session_state.pop("investment_ai_explanations",None)
        st.success(f"Scan saved · {scan['counts']['eligible']} combined-eligible companies · {scan['counts']['provider_failures']} provider failures · Run {scan['run_id'][:10]}")
    except Exception as exc:
        st.error(f"Scan stopped: {type(exc).__name__}: {exc}. You can resume the saved checkpoint below.")
    finally:
        progress.empty(); status.empty()

pending_job=latest_incomplete_scan_job()
if pending_job:
    st.warning(f"An interrupted scan is available to resume. Started: {pending_job.get('created_at')} · checkpoint key {pending_job.get('scan_key','')[:10]}")
    if st.button("↻ Resume interrupted scan",use_container_width=True):
        execute_scan(pending_job["scan_key"])

if st.button("▶ Run a new full DSE scan",type="primary",use_container_width=True):
    execute_scan(uuid.uuid4().hex)

scan=st.session_state.get("investment_scan_result")
if scan is None:
    run,saved=latest_scan()
    if run:
        st.caption(f"Loaded saved scan · {run.get('scan_at')} · scoring version {run.get('scoring_version')}")
        all_rows=saved
        eligible=saved[saved["eligible"].astype(bool)].copy() if not saved.empty and "eligible" in saved else pd.DataFrame()
        ranked=eligible.sort_values(["combined_score","fundamental_coverage","liquidity_score","symbol"],ascending=[False,False,False,True]) if not eligible.empty else pd.DataFrame()
        if not ranked.empty and "rank" not in ranked:
            ranked.insert(0,"rank",range(1,len(ranked)+1))
        scan={"run_id":run["run_id"],"ranked":ranked,"all_rows":all_rows,"counts":json.loads(run.get("counts_json","{}"))}
    else:
        scan=None

if scan is None:
    st.info("No saved investment scan yet. Run the full DSE scan to populate the three research lists.")
    st.stop()

counts=scan.get("counts",{})
metrics=st.columns(5)
for col,label,key in zip(metrics,["Discovered","Attempted","Processed","Combined eligible","Excluded"],["discovered","attempted","history_and_fundamental_processed","eligible","excluded"]):
    col.metric(label,f"{counts.get(key,0):,}")
st.caption(f"Universe: {counts.get('universe_source','Not recorded')} · Provider market status: {counts.get('market_status','Unknown')}")

all_rows=scan.get("all_rows",pd.DataFrame())
if not isinstance(all_rows,pd.DataFrame): all_rows=pd.DataFrame(all_rows)
ranked=scan.get("ranked",pd.DataFrame())
if not isinstance(ranked,pd.DataFrame): ranked=pd.DataFrame(ranked)

fundamental_top=pd.DataFrame()
technical_top=pd.DataFrame()
if not all_rows.empty:
    if "fundamental_eligible" in all_rows:
        fundamental_top=all_rows[all_rows["fundamental_eligible"].astype(bool)].copy()
    if "technical_eligible" in all_rows:
        technical_top=all_rows[all_rows["technical_eligible"].astype(bool)].copy()
if not fundamental_top.empty:
    fundamental_top=fundamental_top.sort_values(["fundamental_score","fundamental_coverage","symbol"],ascending=[False,False,True]).head(10)
if not technical_top.empty:
    technical_top=technical_top.sort_values(["technical_score","technical_coverage","symbol"],ascending=[False,False,True]).head(10)
if not ranked.empty:
    ranked=ranked.sort_values(["combined_score","fundamental_coverage","liquidity_score","symbol"],ascending=[False,False,False,True]).head(10).copy()

tab_f,tab_t,tab_c=st.tabs(["🌱 Best Fundamental 10","📈 Best Technical 10","🏆 Best Combined 10"])
with tab_f:
    st.caption("Financial quality only. Requires at least 70% fundamental field coverage and positive EPS. Technical and liquidity eligibility are not applied to this separate list.")
    if fundamental_top.empty:
        st.info("No company met the fundamental eligibility rules.")
    else:
        cols=["symbol","company","fundamental_score","fundamental_coverage","missing_fundamentals","fundamentals"]
        st.dataframe(fundamental_top[[c for c in cols if c in fundamental_top]].rename(columns={"symbol":"Symbol","company":"Company","fundamental_score":"Fundamental score","fundamental_coverage":"Coverage %"}),use_container_width=True,hide_index=True)
with tab_t:
    st.caption("Technical quality only. Requires at least 55 daily observations and a non-stale history. Not a buy signal.")
    if technical_top.empty:
        st.info("No company met the technical eligibility rules.")
    else:
        cols=["symbol","company","technical_score","technical_coverage","price","technical"]
        st.dataframe(technical_top[[c for c in cols if c in technical_top]].rename(columns={"symbol":"Symbol","company":"Company","technical_score":"Technical score","technical_coverage":"Coverage %","price":"Latest price"}),use_container_width=True,hide_index=True)
with tab_c:
    st.caption("Combined score = Fundamental 55% + Technical 30% + Liquidity 15%. Ownership is not scored because comparable ownership data is not yet integrated.")
    if ranked.empty:
        st.warning("No stock passed all eligibility checks. The Top 10 will not be filled with incomplete candidates.")
    else:
        cols=["rank","symbol","company","price","combined_score","fundamental_score","fundamental_coverage","technical_score","liquidity_score","median_value_bdt_proxy","data_confidence"]
        st.dataframe(ranked[[c for c in cols if c in ranked]].rename(columns={"rank":"Rank","symbol":"Symbol","company":"Company","price":"Latest price ৳","combined_score":"Combined","fundamental_score":"Fundamental","fundamental_coverage":"Fundamental coverage %","technical_score":"Technical","liquidity_score":"Liquidity","median_value_bdt_proxy":"Median daily value proxy ৳","data_confidence":"Data confidence"}),use_container_width=True,hide_index=True)
        st.download_button("Download combined Top 10 CSV",ranked.to_csv(index=False).encode("utf-8-sig"),"invest_ai_bd_top10.csv","text/csv")

if not ranked.empty:
    st.subheader("Track combined shortlist in Personal Learning Engine")
    st.caption("The combined score is a research shortlist, not a buy signal. Saved entries are recorded as WATCH so future price performance can be measured without pretending the score is an explicit trade instruction.")
    strategy = st.selectbox("Tracking strategy", ["SHORT_TERM", "LONG_TERM"], key="top10_tracking_strategy")
    profile = intel.load_profile()
    horizon_options = [5, 10, 20, 30, 60] if strategy == "SHORT_TERM" else [60, 90, 120, 180, 250]
    default_horizon = int(profile.get("short_horizon", 10) if strategy == "SHORT_TERM" else profile.get("long_horizon", 180))
    horizon = st.selectbox(
        "Evaluation horizon (trading sessions)", horizon_options,
        index=horizon_options.index(default_horizon) if default_horizon in horizon_options else 1,
        key="top10_tracking_horizon",
    )
    scan_model = f"INVEST-AI BD Combined Score · {scan.get('run_id', '')}"
    existing = [r for r in intel.list_recommendations(limit=2000) if r.get("model_name") == scan_model]
    if existing:
        st.caption(f"This scan is already in the learning ledger ({len(existing)} entries).")
    if st.button("Record Top 10 as WATCH candidates", type="primary", disabled=bool(existing)):
        saved_count, skipped_count = 0, 0
        for _, row in ranked.iterrows():
            if str(row.get("price_source", "")).strip().lower() != "current trade feed":
                skipped_count += 1
                continue
            try:
                price = float(row.get("price"))
                if pd.isna(price) or price <= 0:
                    skipped_count += 1
                    continue
                thesis = (
                    f"Combined research score {row.get('combined_score')}; "
                    f"fundamental {row.get('fundamental_score')} ({row.get('fundamental_coverage')}% coverage); "
                    f"technical {row.get('technical_score')}; liquidity proxy {row.get('liquidity_score')}. "
                    "This is a WATCH shortlist entry, not a BUY recommendation."
                )
                intel.record_recommendation({
                    "symbol": str(row.get("symbol", "")).upper(),
                    "strategy": strategy, "stance": "WATCH",
                    "horizon_sessions": horizon, "reference_price": price,
                    "thesis": thesis, "risks": "Review issuer disclosures, data freshness, execution liquidity and missing fundamentals.",
                    "model_name": scan_model, "data_asof": date.today().isoformat(),
                    "evidence": {"scan_run_id": scan.get("run_id"), "score_row": row.to_dict()},
                })
                saved_count += 1
            except Exception:
                skipped_count += 1
        st.success(f"Saved {saved_count} WATCH candidates to the Personal Learning Engine; skipped {skipped_count} unverified or invalid-price rows.")
    st.subheader("Combined shortlist research cards")
    for _,row in ranked.iterrows():
        with st.expander(f"#{int(row.get('rank',0))} · {row.get('symbol')} · {row.get('combined_score')}"):
            a,b,c=st.columns(3)
            a.metric("Fundamental",f"{row.get('fundamental_score')} / 100",f"{row.get('fundamental_coverage')}% coverage")
            b.metric("Technical",f"{row.get('technical_score')} / 100")
            c.metric("Liquidity",f"{row.get('liquidity_score')} / 100")
            st.write("**Missing fundamental fields:**",", ".join(row.get("missing_fundamentals",[])) or "None identified")
            tech=row.get("technical",{})
            st.write("**Technical evidence:**",f"RSI {tech.get('rsi')} · 20-session return {tech.get('return_20')}% · volume ratio {tech.get('volume_ratio')}x · history date {tech.get('history_date')}")
            st.write("**Liquidity evidence:** Median daily close × volume proxy =",row.get("median_value_bdt_proxy"),"BDT. This is not verified exchange turnover.")
            st.write("**Price source:**",row.get("price_source"),"· **Data confidence:**",row.get("data_confidence"))
    if st.button("✨ Generate AI explanations for combined Top 10",use_container_width=True):
        with st.spinner("Generating evidence-constrained explanations…"):
            ai=explain_candidates(ranked.to_dict("records"),scan.get("run_id",""))
        st.session_state["investment_ai_explanations"]=ai
        try:
            save_explanations(scan.get("run_id",""),ai.get("provider","Unknown"),ai.get("explanations",[]))
        except Exception as exc:
            st.warning(f"AI text is available in this session but could not be saved: {type(exc).__name__}")
    ai=st.session_state.get("investment_ai_explanations")
    if ai:
        st.subheader("AI research explanations")
        st.caption(f"Provider: {ai.get('provider')} · Numerical ranking remains unchanged.")
        if ai.get("warning"): st.warning(ai["warning"])
        for item in ai.get("explanations",[]):
            with st.expander(f"{item.get('symbol')} · Research thesis"):
                st.write(item.get("thesis",""))
                for heading,key in [("Supporting evidence","supporting_evidence"),("Risks","risks"),("Missing information","missing_information"),("Thesis invalidation conditions","thesis_invalidation_conditions")]:
                    st.markdown(f"**{heading}**")
                    for value in item.get(key,[]): st.write("•",value)
                st.caption(item.get("horizon_note",""))

if not all_rows.empty:
    with st.expander(f"Full scan audit trail ({len(all_rows)} symbols)"):
        st.dataframe(all_rows,use_container_width=True,hide_index=True)
        st.download_button("Download full audit CSV",all_rows.to_csv(index=False).encode("utf-8-sig"),"invest_ai_bd_full_scan_audit.csv","text/csv")
with st.expander("Previous scan history"):
    previous=scan_history(20)
    if previous: st.dataframe(pd.DataFrame(previous),use_container_width=True,hide_index=True)
    else: st.info("No previous scans.")
st.caption("Scores are initial research parameters, not historically validated predictors. Fundamental fields are not yet sector-adjusted. Verify reporting periods, provider units, exchange disclosures and execution liquidity independently.")
