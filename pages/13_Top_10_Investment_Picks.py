"""Top 10 DSE investment research shortlist."""
from __future__ import annotations
import json
import pandas as pd
import streamlit as st
from investment_scan import run_full_scan
from scan_store import latest_scan, scan_history
from ai_explanations import explain_candidates
from scan_store import save_explanations

st.set_page_config(page_title="Top 10 Investment Picks | INVEST-AI BD",page_icon="🏆",layout="wide")
st.title("🏆 Top 10 Investment Picks")
st.caption("Deterministic, coverage-aware DSE screening. AI explains the evidence; it does not calculate or alter the ranking.")

with st.sidebar:
    st.subheader("Scan configuration")
    coverage=st.slider("Minimum fundamental coverage (%)",50,100,70,5)
    min_liquidity=st.number_input("Minimum median daily value proxy (BDT)",min_value=0,step=100000,value=0,
        help="Uses median daily close × volume as a proxy because provider traded-value units have not yet been independently verified.")
    st.caption("Full scan is sequential to avoid overloading BDShare. Runtime depends on provider response times.")

if st.button("▶ Run full DSE scan",type="primary",use_container_width=True):
    p=st.progress(0.0); status=st.empty()
    try:
        with st.spinner("Scanning discovered DSE trading codes and current-feed symbols…"):
            result=run_full_scan(progress=p,status=status,min_fundamental_coverage=coverage,min_liquidity_proxy=min_liquidity)
        st.session_state["top10_run_id"]=result["run_id"]
        st.session_state["top10_scan_result"]=result
        st.session_state.pop("top10_explanations",None)
        st.success(f"Scan completed · {result['counts']['eligible']} eligible candidates · Run {result['run_id'][:10]}")
    except Exception as exc:
        st.error(f"Scan could not be completed: {type(exc).__name__}: {exc}")
    finally:
        p.empty(); status.empty()

result=st.session_state.get("top10_scan_result")
if result is None:
    run, saved=latest_scan()
    if run:
        st.caption(f"Showing last saved scan: {run.get('scan_at')} · Scoring version {run.get('scoring_version')}")
        result={"run_id":run["run_id"],"ranked":saved[saved.get("eligible",False)==True] if not saved.empty and "eligible" in saved else pd.DataFrame(),
                "all_rows":saved,"counts":json.loads(run.get("counts_json","{}"))}
    else:
        result=None

if result is None:
    st.info("Run a full scan to generate the first evidence-backed shortlist. No sample stocks or fabricated scores are shown.")
    st.stop()

counts=result.get("counts",{})
cols=st.columns(5)
for col,label,key in zip(cols,["Discovered","Attempted","Processed","Eligible","Excluded"],["discovered","attempted","history_and_fundamental_processed","eligible","excluded"]):
    col.metric(label,f"{counts.get(key,0):,}")

all_rows=result.get("all_rows",pd.DataFrame())
if not isinstance(all_rows,pd.DataFrame): all_rows=pd.DataFrame(all_rows)
if not all_rows.empty:
    fundamental_top=all_rows[all_rows.get("fundamental_eligible",False)==True].copy() if "fundamental_eligible" in all_rows else pd.DataFrame()
    technical_top=all_rows[all_rows.get("technical_eligible",False)==True].copy() if "technical_eligible" in all_rows else pd.DataFrame()
    if not fundamental_top.empty:
        fundamental_top=fundamental_top.sort_values(["fundamental_score","fundamental_coverage","symbol"],ascending=[False,False,True]).head(10)
    if not technical_top.empty:
        technical_top=technical_top.sort_values(["technical_score","technical_coverage","symbol"],ascending=[False,False,True]).head(10)
    ft,tt,ct=st.tabs(["Best Fundamental 10","Best Technical 10","Best Combined 10"])
    with ft:
        st.caption("Fundamental eligibility only: at least 70% field coverage and positive EPS. Technical and liquidity filters are not applied to this separate research list.")
        if fundamental_top.empty: st.info("No companies meet the fundamental coverage rules.")
        else: st.dataframe(fundamental_top[[c for c in ["symbol","fundamental_score","fundamental_coverage","fundamentals","missing_fundamentals"] if c in fundamental_top]].rename(columns={"symbol":"Symbol","fundamental_score":"Fundamental score","fundamental_coverage":"Coverage %"}),use_container_width=True,hide_index=True)
    with tt:
        st.caption("Technical eligibility only: at least 55 history observations and non-stale history. This is not a buy signal.")
        if technical_top.empty: st.info("No companies meet the technical history rules.")
        else: st.dataframe(technical_top[[c for c in ["symbol","technical_score","technical_coverage","price","technical"] if c in technical_top]].rename(columns={"symbol":"Symbol","technical_score":"Technical score","technical_coverage":"Coverage %","price":"Latest price"}),use_container_width=True,hide_index=True)
    with ct:
        st.caption("The combined list below applies all eligibility filters and the 55/30/15 deterministic weighting.")

ranked=result.get("ranked",pd.DataFrame())
if not isinstance(ranked,pd.DataFrame): ranked=pd.DataFrame(ranked)
if ranked.empty:
    st.warning("No stocks met all eligibility rules. The page will not fill the Top 10 with incomplete candidates.")
else:
    top=ranked.head(10).copy()
    show=[c for c in ["rank","symbol","price","combined_score","fundamental_score","fundamental_coverage","technical_score","liquidity_score","median_value_bdt_proxy","data_confidence"] if c in top]
    st.subheader("Top qualifying candidates")
    st.dataframe(top[show].rename(columns={"rank":"Rank","symbol":"Symbol","price":"Latest price (৳)","combined_score":"Combined","fundamental_score":"Fundamental","fundamental_coverage":"Fundamental coverage %","technical_score":"Technical","liquidity_score":"Liquidity","median_value_bdt_proxy":"Median value proxy (৳)","data_confidence":"Data confidence"}),
                 use_container_width=True,hide_index=True)
    st.caption("Combined score = Fundamental 55% + Technical 30% + Liquidity 15%. Ownership extraction is not integrated in this release and is not scored.")
    st.download_button("Download Top 10 CSV",top.to_csv(index=False).encode("utf-8-sig"),"invest_ai_bd_top10.csv","text/csv")

    st.subheader("Candidate research cards")
    for _,row in top.iterrows():
        with st.expander(f"#{int(row.get('rank',0))} · {row.get('symbol')} · Combined {row.get('combined_score')}"):
            a,b,c=st.columns(3)
            a.metric("Fundamental",f"{row.get('fundamental_score')} / 100",f"{row.get('fundamental_coverage')}% coverage")
            b.metric("Technical",f"{row.get('technical_score')} / 100")
            c.metric("Liquidity",f"{row.get('liquidity_score')} / 100")
            st.write("**Fundamental fields missing:**",", ".join(row.get("missing_fundamentals",[])) or "None identified")
            tech=row.get("technical",{})
            st.write("**Technical evidence:**",f"RSI {tech.get('rsi')} · 20-session return {tech.get('return_20')}% · volume ratio {tech.get('volume_ratio')}x · history date {tech.get('history_date')}")
            st.write("**Liquidity:** Median daily close × volume proxy =",row.get("median_value_bdt_proxy"),"BDT. This is not verified exchange turnover.")
            st.write("**Price source:**",row.get("price_source"),"· **Data confidence:**",row.get("data_confidence"))

    if st.button("✨ Generate AI explanations for these candidates",use_container_width=True):
        payload=top.to_dict("records")
        with st.spinner("Generating evidence-constrained explanations…"):
            ai_result=explain_candidates(payload,result.get("run_id",""))
            st.session_state["top10_explanations"]=ai_result
            try:
                save_explanations(result.get("run_id",""),ai_result.get("provider","Unknown"),ai_result.get("explanations",[]))
            except Exception as exc:
                st.warning(f"AI explanation is available for this session but could not be saved: {type(exc).__name__}")
    ai=st.session_state.get("top10_explanations")
    if ai:
        st.subheader("AI research explanations")
        st.caption(f"Provider: {ai.get('provider')}. Ranking and numerical scores are unchanged.")
        if ai.get("warning"): st.warning(ai["warning"])
        for item in ai.get("explanations",[]):
            with st.expander(f"{item.get('symbol')} · Research thesis"):
                st.write(item.get("thesis",""))
                st.write("**Supporting evidence**")
                for x in item.get("supporting_evidence",[]): st.write("•",x)
                st.write("**Risks**")
                for x in item.get("risks",[]): st.write("•",x)
                st.write("**Missing information**")
                for x in item.get("missing_information",[]): st.write("•",x)
                st.write("**Thesis invalidation conditions**")
                for x in item.get("thesis_invalidation_conditions",[]): st.write("•",x)
                st.caption(item.get("horizon_note",""))

all_rows=result.get("all_rows",pd.DataFrame())
if isinstance(all_rows,pd.DataFrame) and not all_rows.empty:
    with st.expander(f"Full scan audit trail ({len(all_rows)} symbols)"):
        audit=all_rows.copy()
        st.dataframe(audit,use_container_width=True,hide_index=True)
        st.download_button("Download full audit CSV",audit.to_csv(index=False).encode("utf-8-sig"),"invest_ai_bd_full_scan_audit.csv","text/csv")

with st.expander("Previous scan history"):
    hist=scan_history(20)
    if hist: st.dataframe(pd.DataFrame(hist),use_container_width=True,hide_index=True)
    else: st.info("No previous scan runs.")
st.caption("Research shortlist only. Data coverage, reporting periods, sector-specific valuation and exchange disclosures must be checked before any investment decision.")
