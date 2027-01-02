"""Sequential, resumable DSE scan orchestration."""
from __future__ import annotations
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo
import pandas as pd
from common import bd_functions, get_market_snapshot, get_history
from combined_scoring import extract_fundamentals, calculate_candidate, rank_candidates
from scan_store import (save_scan, start_scan_job, save_checkpoint,
                        load_checkpoints, finish_scan_job)


def _symbols(raw):
    if isinstance(raw,(list,tuple)) and raw and all(not isinstance(x,(dict,list,tuple)) for x in raw):
        return sorted({str(x).strip().upper() for x in raw if str(x).strip() and str(x).lower()!="nan"})
    if isinstance(raw,pd.DataFrame):
        df=raw.copy()
    elif isinstance(raw,(list,tuple,dict)):
        df=pd.DataFrame(raw)
    else:
        return []
    df.columns=[str(c).strip().lower().replace(" ","_") for c in df.columns]
    col=next((c for c in df.columns if c in ("symbol","trading_code","code","tradingcode")),None)
    if col is None and len(df.columns)==1:
        col=df.columns[0]
    if col is None and str(df.index.name or "").lower() in ("symbol","trading_code","code","tradingcode"):
        df=df.reset_index()
        col=df.columns[0]
    if col is None: return []
    return sorted({str(x).strip().upper() for x in df[col].dropna() if str(x).strip() and str(x).lower()!="nan"})


def _company_name(details):
    if isinstance(details,pd.DataFrame) and not details.empty:
        row=details.iloc[0].to_dict()
    elif isinstance(details,dict):
        row=details
    else:
        return ""
    for key,value in row.items():
        name=str(key).strip().lower().replace("_"," ")
        if any(token in name for token in ("company name","security name","issuer name","name of company")):
            if value is not None and str(value).strip():
                return str(value).strip()
    return ""


def run_full_scan(progress=None,status=None,min_fundamental_coverage=70,
                  min_liquidity_proxy=0,scan_key=None):
    fns,err=bd_functions()
    if err: raise RuntimeError(err)
    prices,market_status,market_info,feed_error=get_market_snapshot()
    if feed_error or prices is None or prices.empty:
        raise RuntimeError(feed_error or "Current market feed unavailable")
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
    universe=sorted(set(discovered)|set(live))
    if not universe: raise RuntimeError("No DSE symbols discovered from provider.")
    try: pe_data=fns["get_latest_pe"]()
    except Exception: pe_data=pd.DataFrame()

    scan_key=scan_key or uuid.uuid4().hex
    config={"min_fundamental_coverage":min_fundamental_coverage,
            "min_liquidity_proxy":min_liquidity_proxy}
    start_scan_job(scan_key,universe,config)
    checkpoints=load_checkpoints(scan_key)
    rows=[]; exclusions=[]; failures=0

    for i,symbol in enumerate(universe):
        checkpoint=checkpoints.get(symbol)
        if checkpoint and checkpoint.get("status")=="done":
            payload=checkpoint.get("payload",{})
            if payload.get("kind")=="candidate":
                rows.append(payload.get("data",{}))
            elif payload.get("kind")=="exclusion":
                exclusions.append(payload.get("data",{}))
            if progress: progress.progress((i+1)/len(universe))
            if status: status.write(f"Restored checkpoint for {symbol} · {i+1:,}/{len(universe):,}")
            continue

        if status: status.write(f"Analysing {symbol} · {i+1:,}/{len(universe):,}")
        price_row=live.get(symbol,{})
        source=str(price_row.get("price_source","Missing / invalid"))
        if source=="nan": source="Missing / invalid"
        try:
            history,herr=get_history(symbol,550)
            if history is None or history.empty:
                record={"symbol":symbol,"status":"excluded","reason":herr or "No historical data"}
                exclusions.append(record)
                save_checkpoint(scan_key,symbol,"done",{"kind":"exclusion","data":record})
            else:
                try: details=fns["get_company_details"](symbol)
                except Exception: details=None
                fundamentals=extract_fundamentals(details,pe_data,symbol)
                candidate=calculate_candidate(symbol,_company_name(details),history,fundamentals,price_row.get("ltp"),source)
                candidate["history_rows"]=len(history)
                candidate["history_date"]=str(history["date"].iloc[-1].date()) if "date" in history and len(history) else None
                candidate["scan_universe"]="trading-code/current-feed union"
                candidate["eligible"]=bool(candidate["eligible"] and candidate["fundamental_coverage"]>=min_fundamental_coverage)
                if candidate.get("median_value_bdt_proxy") is not None and candidate["median_value_bdt_proxy"]<min_liquidity_proxy:
                    candidate["eligible"]=False
                    candidate["exclusion_reasons"].append("Below configured liquidity proxy threshold")
                rows.append(candidate)
                save_checkpoint(scan_key,symbol,"done",{"kind":"candidate","data":candidate})
        except Exception as exc:
            record={"symbol":symbol,"status":"provider_error","reason":f"{type(exc).__name__}: {exc}"}
            exclusions.append(record)
            save_checkpoint(scan_key,symbol,"error",{"kind":"exclusion","data":record})
            failures+=1
        if progress: progress.progress((i+1)/len(universe))

    ranked=rank_candidates(rows)
    ranked_symbols=set(ranked["symbol"]) if not ranked.empty else set()
    for row in rows:
        if row["symbol"] not in ranked_symbols:
            exclusions.append({"symbol":row["symbol"],"status":"excluded",
                               "reason":"; ".join(row.get("exclusion_reasons",[])) or "Not eligible"})
    market_dates = [
        pd.to_datetime(row.get("history_date"), errors="coerce")
        for row in rows
        if row.get("history_date")
    ]
    valid_market_dates = [value for value in market_dates if not pd.isna(value)]
    latest_market_date = max(valid_market_dates).date() if valid_market_dates else None
    dhaka_now = datetime.now(ZoneInfo("Asia/Dhaka"))
    market_data_age_days = (
        max(0, (dhaka_now.date() - latest_market_date).days)
        if latest_market_date else None
    )
    counts={"discovered":len(universe),"attempted":len(universe),
            "history_and_fundamental_processed":len(rows),"eligible":len(ranked),
            "excluded":len(universe)-len(ranked),"provider_failures":failures,
            "universe_source":"current trading-code list ∪ current price feed",
            "market_status":str(market_status),
            "recommendation_at":dhaka_now.isoformat(),
            "latest_market_data_date":latest_market_date.isoformat() if latest_market_date else None,
            "market_data_age_days":market_data_age_days}
    by_symbol={r["symbol"]:r for r in rows}
    for rank,row in enumerate(ranked.to_dict("records") if not ranked.empty else [],1):
        by_symbol[row["symbol"]]["rank"]=rank
    for record in exclusions:
        sym=record["symbol"]
        if sym not in by_symbol:
            by_symbol[sym]={"symbol":sym,"eligible":False,"combined_score":None,
                            "exclusion_reasons":[record.get("reason","Unknown exclusion")],
                            "scan_status":record.get("status","excluded")}
        elif not by_symbol[sym].get("eligible"):
            by_symbol[sym]["scan_status"]=record.get("status","excluded")
    persisted=list(by_symbol.values())
    run_id=save_scan(persisted,counts,config)
    finish_scan_job(scan_key,"needs_retry" if failures else "completed")
    return {"run_id":run_id,"scan_key":scan_key,"ranked":ranked,
            "all_rows":pd.DataFrame(persisted),"exclusions":pd.DataFrame(exclusions),
            "counts":counts}
