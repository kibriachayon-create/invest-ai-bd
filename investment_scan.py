"""Sequential, checkpoint-friendly DSE scan orchestration."""
from __future__ import annotations
import json
import os
import time
import pandas as pd
import streamlit as st
from common import bd_functions, get_market_snapshot, get_history
from combined_scoring import extract_fundamentals, calculate_candidate, rank_candidates
from scan_store import save_scan


def _symbols(raw):
    if isinstance(raw,pd.DataFrame):
        df=raw.copy()
    elif isinstance(raw,(list,tuple,dict)):
        df=pd.DataFrame(raw)
    else:
        return []
    df.columns=[str(c).strip().lower().replace(" ","_") for c in df.columns]
    col=next((c for c in df.columns if c in ("symbol","trading_code","code","tradingcode")),None)
    if col is None and len(df.columns)==1:
        df=df.reset_index(); col=next((c for c in df.columns if "index" in c or "code" in c),None)
    if col is None: return []
    return sorted({str(x).strip().upper() for x in df[col].dropna() if str(x).strip() and str(x).lower()!="nan"})


def run_full_scan(progress=None, status=None, min_fundamental_coverage=70, min_liquidity_proxy=0):
    fns,err=bd_functions()
    if err: raise RuntimeError(err)
    prices,market_status,market_info,feed_error=get_market_snapshot()
    if feed_error or prices is None or prices.empty: raise RuntimeError(feed_error or "Current market feed unavailable")
    prices=prices.copy()
    prices["symbol"]=prices["symbol"].astype(str).str.upper().str.strip()
    prices["ltp"]=pd.to_numeric(prices.get("ltp"),errors="coerce")
    prices=prices.drop_duplicates("symbol",keep="last")
    live={r["symbol"]:r for _,r in prices.iterrows() if pd.notna(r.get("ltp")) and r.get("ltp")>0}
    try:
        codes=fns["get_current_trading_code"]()
        discovered=_symbols(codes)
    except Exception:
        discovered=[]
    # Union makes omissions visible; a current price alone does not prove complete listing coverage.
    universe=sorted(set(discovered)|set(live))
    if not universe: raise RuntimeError("No DSE symbols discovered from provider.")
    try: pe_data=fns["get_latest_pe"]()
    except Exception: pe_data=pd.DataFrame()
    rows=[]; exclusions=[]; failures=0
    for i,symbol in enumerate(universe):
        if status: status.write(f"Analysing {symbol} · {i+1:,}/{len(universe):,}")
        price_row=live.get(symbol,{})
        source=str(price_row.get("price_source","Missing / invalid"))
        if source=="nan": source="Missing / invalid"
        try:
            history,herr=get_history(symbol,550)
            if history is None or history.empty:
                exclusions.append({"symbol":symbol,"status":"excluded","reason":herr or "No historical data"})
                failures+=1
            else:
                try: details=fns["get_company_details"](symbol)
                except Exception: details=None
                fundamentals=extract_fundamentals(details,pe_data,symbol)
                candidate=calculate_candidate(symbol,"",history,fundamentals,price_row.get("ltp"),source)
                candidate["history_rows"]=len(history)
                candidate["history_date"]=str(history["date"].iloc[-1].date()) if "date" in history and len(history) else None
                candidate["scan_universe"]="trading-code/current-feed union"
                candidate["eligible"]=bool(candidate["eligible"] and candidate["fundamental_coverage"]>=min_fundamental_coverage)
                if candidate.get("median_value_bdt_proxy") is not None and candidate["median_value_bdt_proxy"]<min_liquidity_proxy:
                    candidate["eligible"]=False
                    candidate["exclusion_reasons"].append("Below configured liquidity proxy threshold")
                rows.append(candidate)
        except Exception as exc:
            exclusions.append({"symbol":symbol,"status":"provider_error","reason":f"{type(exc).__name__}: {exc}"})
            failures+=1
        if progress: progress.progress((i+1)/len(universe))
        # Deliberately sequential: do not overload BDShare or its upstream source.
    ranked=rank_candidates(rows)
    ranked_symbols=set(ranked["symbol"]) if not ranked.empty else set()
    for row in rows:
        if row["symbol"] not in ranked_symbols:
            exclusions.append({"symbol":row["symbol"],"status":"excluded","reason":"; ".join(row.get("exclusion_reasons",[])) or "Not eligible"})
    counts={"discovered":len(universe),"attempted":len(universe),"history_and_fundamental_processed":len(rows),
            "eligible":len(ranked),"excluded":len(universe)-len(ranked),"provider_failures":failures,
            "universe_source":"current trading-code list ∪ current price feed","market_status":str(market_status)}
    all_rows=[]
    if not ranked.empty:
        all_rows=ranked.to_dict("records")
        for rank,row in enumerate(all_rows,1):
            by_symbol_rank=row["symbol"]
            if by_symbol_rank in {x["symbol"] for x in rows}:
                next(x for x in rows if x["symbol"]==by_symbol_rank)["rank"]=rank
    # Persist every processed candidate, including excluded rows, for auditability.
    by_symbol={r["symbol"]:r for r in rows}
    for x in exclusions:
        if x["symbol"] not in by_symbol:
            by_symbol[x["symbol"]]={"symbol":x["symbol"],"eligible":False,"combined_score":None,
                                    "exclusion_reasons":[x["reason"]],"scan_status":x["status"]}
        else:
            by_symbol[x["symbol"]]["scan_status"]="excluded"
    for i,r in enumerate(all_rows,1): r["rank"]=i
    persisted=list(by_symbol.values())
    for rank,row in enumerate(ranked.to_dict("records") if not ranked.empty else [],1):
        by_symbol[row["symbol"]]["rank"]=rank
    persisted=list(by_symbol.values())
    run_id=save_scan(persisted,counts,{"min_fundamental_coverage":min_fundamental_coverage,
                                       "min_liquidity_proxy":min_liquidity_proxy})
    return {"run_id":run_id,"ranked":ranked,"all_rows":pd.DataFrame(persisted),
            "exclusions":pd.DataFrame(exclusions),"counts":counts}
