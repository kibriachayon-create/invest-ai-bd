"""Monthly institutional and shareholder movement monitor."""
import json
from datetime import date
import pandas as pd
import streamlit as st
from common import bd_functions
from ownership import find_shareholding_changes
from ui_theme import render_shell

st.set_page_config(page_title="Shareholding Flows | INVEST-AI BD",page_icon="🏦",layout="wide")
render_shell("Shareholding Flows")
st.title("🏦 Monthly Shareholding Movement")
st.caption("Track institutional, foreign, sponsor/director, government and public ownership across reported periods.")
fns,err=bd_functions()
if err: st.error(f"BDShare unavailable: {err}"); st.stop()
def ensure_table():
    with __import__("db").get_conn() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS ownership_history (
          symbol TEXT NOT NULL, period_date TEXT NOT NULL, category TEXT NOT NULL,
          holding_pct DOUBLE PRECISION, previous_period_date TEXT, change_pct DOUBLE PRECISION,
          captured_at TEXT DEFAULT CURRENT_TIMESTAMP, source_note TEXT,
          PRIMARY KEY(symbol,period_date,category))""")
def save_snapshot(symbol,res):
    ensure_table()
    latest=pd.to_datetime(res.get("latest_date"),errors="coerce")
    prev=pd.to_datetime(res.get("prev_date"),errors="coerce")
    if pd.isna(latest) or pd.isna(prev) or latest==prev:
        return 0
    n=0
    with __import__("db").get_conn() as c:
        for cat,val in (res.get("latest_values") or {}).items():
            chg=(res.get("changes") or {}).get(cat)
            if pd.isna(val): continue
            c.execute("""INSERT INTO ownership_history
              (symbol,period_date,category,holding_pct,previous_period_date,change_pct,source_note)
              VALUES (?,?,?,?,?,?,?)
              ON CONFLICT(symbol,period_date,category) DO UPDATE SET
              holding_pct=excluded.holding_pct, previous_period_date=excluded.previous_period_date,
              change_pct=excluded.change_pct, source_note=excluded.source_note""",
              (symbol,latest.date().isoformat(),cat,float(val),prev.date().isoformat(),float(chg) if pd.notna(chg) else None,"BDShare company-details shareholding table"))
            n+=1
    return n
def read_history(symbol):
    ensure_table()
    with __import__("db").get_conn() as c:
        return c.execute("SELECT * FROM ownership_history WHERE symbol=? ORDER BY period_date DESC,category",(symbol,)).fetchall()
symbol=st.text_input("DSE trading code",placeholder="e.g. GP").strip().upper()
a,b=st.columns([1,1])
with a: run=st.button("Fetch latest reported ownership",type="primary",use_container_width=True,disabled=not symbol)
with b: refresh=st.button("Refresh saved history",use_container_width=True,disabled=not symbol)
if run:
    try:
        with st.spinner(f"Fetching company disclosures for {symbol}…"):
            raw=fns["get_company_details"](symbol)
            res=find_shareholding_changes(raw)
        if not res:
            st.warning("No comparable shareholding table was detected. No movement has been inferred.")
        elif pd.to_datetime(res.get("latest_date"))==pd.to_datetime(res.get("prev_date")):
            st.warning("Provider returned only one reporting period or no dated comparison. Historical movement cannot be confirmed.")
            st.json({"latest_date":str(res.get("latest_date")),"available_categories":list((res.get("latest_values") or {}).keys())})
        else:
            saved=save_snapshot(symbol,res)
            st.success(f"Saved {saved} category observations from {res.get('prev_date')} to {res.get('latest_date')}.")
            st.session_state["ownership_last_result"]=res
    except Exception as e: st.error(f"Provider request failed: {type(e).__name__}: {e}")
if symbol:
    rows=read_history(symbol)
    if rows:
        hist=pd.DataFrame(rows)
        st.subheader(f"{symbol} · Reported shareholding history")
        for cat in sorted(hist.category.unique()):
            sub=hist[hist.category.eq(cat)].sort_values("period_date")
            if len(sub)>=2:
                latest=sub.iloc[-1]; prev=sub.iloc[-2]
                delta=float(latest.holding_pct)-float(prev.holding_pct)
                st.metric(cat,f"{latest.holding_pct:.2f}%",f"{delta:+.2f} percentage points")
        st.dataframe(hist[["period_date","category","holding_pct","previous_period_date","change_pct","source_note"]],use_container_width=True,hide_index=True)
        st.download_button("Download ownership history CSV",hist.to_csv(index=False).encode("utf-8-sig"),f"{symbol}_shareholding_history.csv","text/csv")
    else:
        st.info("No saved multi-period observations for this symbol yet. Fetch a report above.")
st.warning("Important: DSE/BDShare company details may expose only the latest table or a two-period comparison, not a complete monthly archive. This page stores only dated, comparable provider observations. It cannot reconstruct months that were never published or fetched.")
st.caption("Changes are percentage-point movements in reported ownership, not share counts or proof of net market buying.")
