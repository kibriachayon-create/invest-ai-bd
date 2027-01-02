"""Persistent personal-investment intelligence ledger for INVEST-AI BD.

This module deliberately stores evidence and evaluates outcomes separately from AI prose.
It works through the application's existing SQLite/PostgreSQL connection layer.
"""
from __future__ import annotations

import json
from datetime import date, datetime
from typing import Iterable

import db


def init_intelligence_schema():
    """Create additive tables; safe to call on every app start."""
    if db.IS_POSTGRES:
        ddl = [
            """CREATE TABLE IF NOT EXISTS investment_profile (
                profile_key TEXT PRIMARY KEY, profile_value TEXT,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS recommendation_ledger (
                id BIGSERIAL PRIMARY KEY, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                symbol TEXT NOT NULL, strategy TEXT NOT NULL, stance TEXT NOT NULL,
                horizon_sessions INTEGER NOT NULL, reference_price DOUBLE PRECISION,
                entry_low DOUBLE PRECISION, entry_high DOUBLE PRECISION,
                target_price DOUBLE PRECISION, invalidation_price DOUBLE PRECISION,
                confidence DOUBLE PRECISION, thesis TEXT, risks TEXT, evidence_json TEXT,
                model_name TEXT, data_asof TEXT, status TEXT DEFAULT 'OPEN',
                UNIQUE(symbol, strategy, created_at))""",
            """CREATE TABLE IF NOT EXISTS recommendation_outcomes (
                id BIGSERIAL PRIMARY KEY, recommendation_id BIGINT NOT NULL,
                horizon_sessions INTEGER NOT NULL, evaluated_on TEXT NOT NULL,
                entry_price DOUBLE PRECISION, exit_price DOUBLE PRECISION,
                return_pct DOUBLE PRECISION, benchmark_return_pct DOUBLE PRECISION,
                outcome TEXT, UNIQUE(recommendation_id, horizon_sessions))""",
            """CREATE TABLE IF NOT EXISTS economic_observations (
                id BIGSERIAL PRIMARY KEY, indicator TEXT NOT NULL, value TEXT NOT NULL,
                unit TEXT, period TEXT, source TEXT NOT NULL, source_url TEXT,
                observed_on TEXT NOT NULL, notes TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""",
        ]
    else:
        ddl = [
            """CREATE TABLE IF NOT EXISTS investment_profile (
                profile_key TEXT PRIMARY KEY, profile_value TEXT,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS recommendation_ledger (
                id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                symbol TEXT NOT NULL, strategy TEXT NOT NULL, stance TEXT NOT NULL,
                horizon_sessions INTEGER NOT NULL, reference_price REAL,
                entry_low REAL, entry_high REAL, target_price REAL, invalidation_price REAL,
                confidence REAL, thesis TEXT, risks TEXT, evidence_json TEXT,
                model_name TEXT, data_asof TEXT, status TEXT DEFAULT 'OPEN',
                UNIQUE(symbol, strategy, created_at))""",
            """CREATE TABLE IF NOT EXISTS recommendation_outcomes (
                id INTEGER PRIMARY KEY AUTOINCREMENT, recommendation_id INTEGER NOT NULL,
                horizon_sessions INTEGER NOT NULL, evaluated_on TEXT NOT NULL,
                entry_price REAL, exit_price REAL, return_pct REAL,
                benchmark_return_pct REAL, outcome TEXT,
                UNIQUE(recommendation_id, horizon_sessions))""",
            """CREATE TABLE IF NOT EXISTS economic_observations (
                id INTEGER PRIMARY KEY AUTOINCREMENT, indicator TEXT NOT NULL,
                value TEXT NOT NULL, unit TEXT, period TEXT, source TEXT NOT NULL,
                source_url TEXT, observed_on TEXT NOT NULL, notes TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP)""",
        ]
    with db.get_conn() as conn:
        for statement in ddl:
            conn.execute(statement)


def save_profile(values: dict):
    init_intelligence_schema()
    with db.get_conn() as conn:
        for key, value in values.items():
            if value is None:
                continue
            conn.execute(
                """INSERT INTO investment_profile(profile_key, profile_value)
                   VALUES (?, ?) ON CONFLICT(profile_key) DO UPDATE SET
                   profile_value=excluded.profile_value,
                   updated_at=CURRENT_TIMESTAMP""",
                (str(key), str(value)),
            )


def load_profile() -> dict:
    init_intelligence_schema()
    with db.get_conn() as conn:
        rows = conn.execute("SELECT profile_key, profile_value FROM investment_profile").fetchall()
    return {r["profile_key"]: r["profile_value"] for r in rows}


def record_recommendation(item: dict) -> int | None:
    init_intelligence_schema()
    symbol = str(item.get("symbol", "")).strip().upper()
    if not symbol:
        raise ValueError("A valid DSE symbol is required.")
    strategy = str(item.get("strategy", "SHORT_TERM")).upper()
    stance = str(item.get("stance", "WATCH")).upper()
    if strategy not in {"SHORT_TERM", "LONG_TERM"}:
        raise ValueError("Strategy must be SHORT_TERM or LONG_TERM.")
    if stance not in {"BUY", "HOLD", "WATCH", "AVOID", "REDUCE", "SELL"}:
        raise ValueError("Unsupported recommendation stance.")
    horizon = max(1, int(item.get("horizon_sessions", 10)))
    evidence = item.get("evidence", [])
    params = (
        symbol, strategy, stance, horizon, item.get("reference_price"),
        item.get("entry_low"), item.get("entry_high"), item.get("target_price"),
        item.get("invalidation_price"), item.get("confidence"),
        str(item.get("thesis", ""))[:4000], str(item.get("risks", ""))[:4000],
        json.dumps(evidence, ensure_ascii=False, default=str),
        str(item.get("model_name", "Manual / Rule-based"))[:120],
        str(item.get("data_asof", ""))[:40],
    )
    with db.get_conn() as conn:
        sql = """INSERT INTO recommendation_ledger
          (symbol,strategy,stance,horizon_sessions,reference_price,entry_low,entry_high,
           target_price,invalidation_price,confidence,thesis,risks,evidence_json,model_name,data_asof)
          VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"""
        if db.IS_POSTGRES:
            row = conn.execute(sql + " RETURNING id", params).fetchone()
            return row["id"] if row else None
        cur = conn.execute(sql, params)
        return cur.lastrowid


def list_recommendations(limit: int = 500) -> list[dict]:
    init_intelligence_schema()
    with db.get_conn() as conn:
        return conn.execute(
            "SELECT * FROM recommendation_ledger ORDER BY created_at DESC, id DESC LIMIT ?",
            (max(1, min(int(limit), 2000)),),
        ).fetchall()


def save_economic_observation(item: dict):
    init_intelligence_schema()
    required = ("indicator", "value", "source", "observed_on")
    missing = [k for k in required if not str(item.get(k, "")).strip()]
    if missing:
        raise ValueError("Required: " + ", ".join(missing))
    with db.get_conn() as conn:
        conn.execute(
            """INSERT INTO economic_observations
            (indicator,value,unit,period,source,source_url,observed_on,notes)
            VALUES (?,?,?,?,?,?,?,?)""",
            tuple(str(item.get(k, ""))[:1000] for k in
                  ("indicator","value","unit","period","source","source_url","observed_on","notes")),
        )


def list_economic_observations(limit: int = 200) -> list[dict]:
    init_intelligence_schema()
    with db.get_conn() as conn:
        return conn.execute(
            "SELECT * FROM economic_observations ORDER BY observed_on DESC, id DESC LIMIT ?",
            (max(1, min(int(limit), 1000)),),
        ).fetchall()


def _normalise_history(history):
    """Accept a DataFrame or iterable of {date, close}; return ordered rows."""
    if hasattr(history, "to_dict"):
        rows = history.to_dict("records")
    else:
        rows = list(history or [])
    cleaned = []
    for row in rows:
        try:
            dt = str(row.get("date", row.get("Date", "")))[:10]
            close = float(row.get("close", row.get("Close")))
            if dt and close > 0:
                cleaned.append((dt, close))
        except (TypeError, ValueError):
            continue
    return sorted({d: p for d, p in cleaned}.items())


def evaluate_recommendation(recommendation: dict, history, horizon_sessions: int | None = None) -> dict:
    """Evaluate at the requested trading-session horizon; never substitute calendar days."""
    rows = _normalise_history(history)
    created = str(recommendation.get("created_at", ""))[:10]
    try:
        start_idx = next(i for i, (d, _) in enumerate(rows) if d >= created)
    except StopIteration:
        return {"status": "PENDING", "reason": "No price observation on/after recommendation date."}
    horizon = int(horizon_sessions if horizon_sessions is not None else recommendation.get("horizon_sessions") or 0)\n    target_idx = start_idx + horizon
    if target_idx >= len(rows):
        return {"status": "PENDING", "reason": "Forward trading-session horizon is not complete."}
    entry = recommendation.get("reference_price") or rows[start_idx][1]
    exit_price = rows[target_idx][1]
    if not entry or entry <= 0:
        return {"status": "PENDING", "reason": "No valid reference price is available."}
    ret = (exit_price / float(entry) - 1) * 100
    stance = str(recommendation.get("stance", "WATCH")).upper()
    if stance in {"BUY", "HOLD"}:
        outcome = "POSITIVE" if ret > 0 else "NEGATIVE" if ret < 0 else "FLAT"
    elif stance in {"SELL", "REDUCE", "AVOID"}:
        outcome = "DEFENSIVE_CORRECT" if ret < 0 else "DEFENSIVE_MISSED" if ret > 0 else "FLAT"
    else:
        outcome = "OBSERVED"
    return {"status": "EVALUATED", "evaluated_on": rows[target_idx][0],
            "entry_price": float(entry), "exit_price": exit_price,
            "return_pct": round(ret, 4), "outcome": outcome}


def persist_outcome(recommendation_id: int, horizon: int, result: dict):
    if result.get("status") != "EVALUATED":
        return False
    init_intelligence_schema()
    with db.get_conn() as conn:
        conn.execute(
            """INSERT INTO recommendation_outcomes
            (recommendation_id,horizon_sessions,evaluated_on,entry_price,exit_price,return_pct,outcome)
            VALUES (?,?,?,?,?,?,?)
            ON CONFLICT(recommendation_id,horizon_sessions) DO UPDATE SET
            evaluated_on=excluded.evaluated_on,entry_price=excluded.entry_price,
            exit_price=excluded.exit_price,return_pct=excluded.return_pct,outcome=excluded.outcome""",
            (recommendation_id, horizon, result["evaluated_on"], result["entry_price"],
             result["exit_price"], result["return_pct"], result["outcome"]),
        )
    return True


def outcome_summary() -> list[dict]:
    init_intelligence_schema()
    with db.get_conn() as conn:
        return conn.execute(
            """SELECT r.strategy,r.model_name,o.horizon_sessions,COUNT(*) AS evaluated,
            AVG(o.return_pct) AS avg_return,
            SUM(CASE WHEN o.return_pct > 0 THEN 1 ELSE 0 END) AS positive_count
            FROM recommendation_outcomes o JOIN recommendation_ledger r
            ON r.id=o.recommendation_id
            GROUP BY r.strategy,r.model_name,o.horizon_sessions
            ORDER BY r.strategy,r.model_name,o.horizon_sessions"""
        ).fetchall()


def economic_sector_implications(indicator: str, value: str) -> list[str]:
    """Conservative scenario prompts; these are not measured causal estimates."""
    name = str(indicator).lower()
    implications = {
        "policy rate": [
            "Higher policy rates can raise funding costs and pressure leveraged borrowers; assess bank asset quality and borrower repayment capacity.",
            "Deposit repricing and lending spreads may affect bank profitability differently; verify each bank's reported net interest margin.",
            "Higher discount rates can weigh on equity valuations; compare earnings growth with the cost of capital.",
        ],
        "inflation": [
            "Persistent inflation can pressure household purchasing power and consumer-facing margins.",
            "RMG manufacturers may face wage, utility and input-cost pressure; export pricing power and order visibility matter.",
            "Banks may see higher nominal credit demand but also greater borrower stress; monitor classified loans and provisioning.",
        ],
        "usd/bdt exchange rate": [
            "A weaker taka may increase imported raw-material and energy costs for import-dependent businesses.",
            "Exporters and remittance-linked businesses may benefit from conversion effects, but imported inputs and foreign-currency liabilities can offset gains.",
            "Review each issuer's disclosed foreign-currency exposure; do not assume all exporters benefit equally.",
        ],
        "foreign exchange reserves": [
            "Reserve pressure can affect import settlement confidence and foreign-currency liquidity conditions.",
            "Import-dependent manufacturers may face supply-chain or working-capital uncertainty if access to foreign currency tightens.",
            "Monitor policy responses and company disclosures before translating reserve movements into an equity view.",
        ],
        "export earnings": [
            "Export growth can support order visibility and capacity utilisation in export-oriented sectors such as RMG.",
            "Check product mix, buyer concentration, margins and shipment data; aggregate export growth does not guarantee issuer-level earnings growth.",
        ],
        "remittance": [
            "Higher remittance inflows can support household consumption and foreign-currency supply.",
            "Potential beneficiaries across consumption and financial services require confirmation from company-level revenue and balance-sheet data.",
        ],
        "gdp growth": [
            "Growth can support demand and credit expansion, but benefits differ by sector and company balance-sheet strength.",
            "Compare reported earnings growth and cash generation with the macro growth narrative.",
        ],
    }
    for key, prompts in implications.items():
        if key in name:
            return prompts
    return [
        "Map the observation to issuer-level revenue, cost, funding and foreign-currency exposures before changing an investment view.",
        "Treat this observation as context only; it is not a standalone buy or sell signal.",
    ]
