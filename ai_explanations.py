"""Evidence-constrained Groq explanations for deterministic DSE candidates."""
from __future__ import annotations
import json
import os
import streamlit as st


def explain_candidates(rows, run_id=""):
    candidates=[]
    for r in rows[:10]:
        candidates.append({
            "symbol":r.get("symbol"),"price":r.get("price"),
            "combined_score":r.get("combined_score"),
            "fundamental_score":r.get("fundamental_score"),
            "fundamental_coverage":r.get("fundamental_coverage"),
            "technical_score":r.get("technical_score"),
            "liquidity_score":r.get("liquidity_score"),
            "median_value_bdt_proxy":r.get("median_value_bdt_proxy"),
            "technical":r.get("technical",{}),
            "missing_fundamentals":r.get("missing_fundamentals",[]),
            "fundamentals":r.get("fundamentals",{}),
        })
    key=""
    try: key=str(st.secrets.get("GROQ_API_KEY","") or "").strip()
    except Exception: key=""
    key=key or os.getenv("GROQ_API_KEY","").strip()
    if not key:
        return {"provider":"Rule-based fallback","explanations":_fallback(candidates),
                "warning":"GROQ_API_KEY is not configured. Rule-based explanations were generated."}
    try:
        from groq import Groq
        client=Groq(api_key=key)
        response=client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            temperature=0.1,
            messages=[
                {"role":"system","content":(
                    "You are a cautious Bangladesh equity research analyst. Explain only facts present in the JSON. "
                    "Do not invent company disclosures, sector facts, news, ownership changes, targets or forecasts. "
                    "The deterministic score already ranks the candidates; do not change ranks or scores. "
                    "For each stock return JSON with symbol, thesis, supporting_evidence, risks, missing_information, "
                    "thesis_invalidation_conditions, horizon_note. State when a field is a proxy or unavailable. "
                    "No buy/sell imperative. Return a JSON object with one key named explanations containing an array of candidate explanations."
                )},
                {"role":"user","content":json.dumps(candidates,default=str)}
            ],
            response_format={"type":"json_object"},
        )
        raw=response.choices[0].message.content
        parsed=json.loads(raw)
        explanations=parsed.get("explanations",parsed.get("stocks",[])) if isinstance(parsed,dict) else parsed
        if not isinstance(explanations,list): raise ValueError("Unexpected explanation response format")
        return {"provider":"Groq · llama-3.3-70b-versatile","explanations":explanations,"warning":None}
    except Exception as exc:
        return {"provider":"Rule-based fallback","explanations":_fallback(candidates),
                "warning":f"AI provider unavailable ({type(exc).__name__}). Deterministic scores are unchanged."}


def _fallback(rows):
    out=[]
    for r in rows:
        t=r.get("technical") or {}
        evidence=[
            f"Fundamental score {r.get('fundamental_score')} with {r.get('fundamental_coverage')}% field coverage.",
            f"Technical score {r.get('technical_score')}; RSI {t.get('rsi')}; 20-session return {t.get('return_20')}%.",
            f"Liquidity score {r.get('liquidity_score')}; median close×volume proxy {r.get('median_value_bdt_proxy')} BDT.",
        ]
        out.append({
            "symbol":r.get("symbol"),
            "thesis":"This candidate passed the configured deterministic eligibility checks. This is a research shortlist entry, not a price forecast.",
            "supporting_evidence":evidence,
            "risks":["Historical signals can reverse; provider data and company disclosures require verification."],
            "missing_information":r.get("missing_fundamentals",[]),
            "thesis_invalidation_conditions":["Fundamental coverage falls below the configured threshold.","Price history becomes stale or technical structure deteriorates.","Liquidity proxy falls materially."],
            "horizon_note":"Use the research horizon selected for the scan; no return is guaranteed."
        })
    return out
