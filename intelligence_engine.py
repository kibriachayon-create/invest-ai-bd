"""Persistent personal-investment intelligence ledger for INVEST-AI BD.

This module deliberately stores evidence and evaluates outcomes separately from AI prose.
It works through the application's existing SQLite/PostgreSQL connection layer.
"""
from __future__ import annotations

import json
import math
from datetime import date, datetime
from typing import Iterable
from zoneinfo import ZoneInfo

import numpy as np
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
        migrations = {
            'excess_return_pct': 'DOUBLE PRECISION',
            'max_drawdown_pct': 'DOUBLE PRECISION',
            'annualized_volatility_pct': 'DOUBLE PRECISION',
            'sharpe_ratio': 'DOUBLE PRECISION',
        }
        if db.IS_POSTGRES:
            existing_rows = conn.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = ?",
                ("recommendation_outcomes",),
            ).fetchall()
            existing_columns = {row["column_name"] for row in existing_rows}
        else:
            existing_rows = conn.execute("PRAGMA table_info(recommendation_outcomes)").fetchall()
            existing_columns = {row["name"] for row in existing_rows}
        for column, sql_type in migrations.items():
            if column not in existing_columns:
                conn.execute(f"ALTER TABLE recommendation_outcomes ADD COLUMN {column} {sql_type}")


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
    created_at = datetime.now(ZoneInfo("Asia/Dhaka")).replace(tzinfo=None).isoformat(timespec="microseconds")
    params = (
        created_at, symbol, strategy, stance, horizon, item.get("reference_price"),
        item.get("entry_low"), item.get("entry_high"), item.get("target_price"),
        item.get("invalidation_price"), item.get("confidence"),
        str(item.get("thesis", ""))[:4000], str(item.get("risks", ""))[:4000],
        json.dumps(evidence, ensure_ascii=False, default=str),
        str(item.get("model_name", "Manual / Rule-based"))[:120],
        str(item.get("data_asof", ""))[:40],
    )
    with db.get_conn() as conn:
        sql = """INSERT INTO recommendation_ledger
          (created_at,symbol,strategy,stance,horizon_sessions,reference_price,entry_low,entry_high,
           target_price,invalidation_price,confidence,thesis,risks,evidence_json,model_name,data_asof)
          VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"""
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


def evaluate_recommendation(recommendation: dict, history, horizon_sessions: int | None = None,
                            benchmark_history=None) -> dict:
    """Evaluate a point-in-time recommendation over trading rows and optional DSEX benchmark."""
    rows = _normalise_history(history)
    created = str(recommendation.get("created_at", ""))[:10]
    try:
        start_idx = next(i for i, (d, _) in enumerate(rows) if d >= created)
    except StopIteration:
        return {"status": "PENDING", "reason": "No price observation on/after recommendation date."}
    horizon = int(horizon_sessions if horizon_sessions is not None else recommendation.get("horizon_sessions") or 0)
    if horizon < 1:
        return {"status": "PENDING", "reason": "A positive trading-session horizon is required."}
    target_idx = start_idx + horizon
    if target_idx >= len(rows):
        return {"status": "PENDING", "reason": "Forward trading-session horizon is not complete."}
    entry = recommendation.get("reference_price") or rows[start_idx][1]
    path = rows[start_idx:target_idx + 1]
    exit_price = path[-1][1]
    if not entry or float(entry) <= 0:
        return {"status": "PENDING", "reason": "No valid reference price is available."}
    ret = (exit_price / float(entry) - 1) * 100
    running_peak = float(entry)
    max_drawdown = 0.0
    for _, price in path:
        running_peak = max(running_peak, price)
        max_drawdown = min(max_drawdown, (price / running_peak - 1) * 100)
    daily = np.asarray([path[i][1] / path[i - 1][1] - 1 for i in range(1, len(path))], dtype=float)
    vol = float(np.std(daily, ddof=1) * math.sqrt(252) * 100) if len(daily) > 1 else None
    benchmark_return = None
    excess_return = None
    sharpe = None
    if benchmark_history is not None:
        benchmark = dict(_normalise_history(benchmark_history))
        aligned = [(d, benchmark[d]) for d, _ in path if d in benchmark]
        if len(aligned) >= 2 and aligned[0][1] > 0:
            benchmark_return = (aligned[-1][1] / aligned[0][1] - 1) * 100
            excess_return = ret - benchmark_return
            bench_daily = {aligned[i][0]: aligned[i][1] / aligned[i - 1][1] - 1
                           for i in range(1, len(aligned))}
            stock_daily = {path[i][0]: path[i][1] / path[i - 1][1] - 1
                           for i in range(1, len(path))}
            common = sorted(set(bench_daily) & set(stock_daily))
            excess_daily = np.asarray([stock_daily[d] - bench_daily[d] for d in common], dtype=float)
            if len(excess_daily) > 1 and np.std(excess_daily, ddof=1) > 0:
                sharpe = float(np.mean(excess_daily) / np.std(excess_daily, ddof=1) * math.sqrt(252))
    if sharpe is None and len(daily) > 1 and np.std(daily, ddof=1) > 0:
        sharpe = float(np.mean(daily) / np.std(daily, ddof=1) * math.sqrt(252))
    stance = str(recommendation.get("stance", "WATCH")).upper()
    if stance in {"BUY", "HOLD"}:
        outcome = "POSITIVE" if ret > 0 else "NEGATIVE" if ret < 0 else "FLAT"
    elif stance in {"SELL", "REDUCE", "AVOID"}:
        outcome = "DEFENSIVE_CORRECT" if ret < 0 else "DEFENSIVE_MISSED" if ret > 0 else "FLAT"
    else:
        outcome = "OBSERVED"
    return {"status": "EVALUATED", "evaluated_on": path[-1][0],
            "entry_price": float(entry), "exit_price": exit_price,
            "return_pct": round(ret, 4),
            "benchmark_return_pct": round(benchmark_return, 4) if benchmark_return is not None else None,
            "excess_return_pct": round(excess_return, 4) if excess_return is not None else None,
            "max_drawdown_pct": round(max_drawdown, 4),
            "annualized_volatility_pct": round(vol, 4) if vol is not None else None,
            "sharpe_ratio": round(sharpe, 4) if sharpe is not None else None,
            "outcome": outcome}


def persist_outcome(recommendation_id: int, horizon: int, result: dict):
    if result.get("status") != "EVALUATED":
        return False
    init_intelligence_schema()
    with db.get_conn() as conn:
        conn.execute(
            """INSERT INTO recommendation_outcomes
            (recommendation_id,horizon_sessions,evaluated_on,entry_price,exit_price,return_pct,
             benchmark_return_pct,excess_return_pct,max_drawdown_pct,annualized_volatility_pct,sharpe_ratio,outcome)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(recommendation_id,horizon_sessions) DO UPDATE SET
            evaluated_on=excluded.evaluated_on,entry_price=excluded.entry_price,
            exit_price=excluded.exit_price,return_pct=excluded.return_pct,
            benchmark_return_pct=excluded.benchmark_return_pct,excess_return_pct=excluded.excess_return_pct,
            max_drawdown_pct=excluded.max_drawdown_pct,
            annualized_volatility_pct=excluded.annualized_volatility_pct,
            sharpe_ratio=excluded.sharpe_ratio,outcome=excluded.outcome""",
            (recommendation_id, horizon, result["evaluated_on"], result["entry_price"],
             result["exit_price"], result["return_pct"], result.get("benchmark_return_pct"),
             result.get("excess_return_pct"), result.get("max_drawdown_pct"),
             result.get("annualized_volatility_pct"), result.get("sharpe_ratio"), result["outcome"]),
        )
    return True


def outcome_summary() -> list[dict]:
    init_intelligence_schema()
    with db.get_conn() as conn:
        return conn.execute(
            """SELECT r.strategy,r.model_name,o.horizon_sessions,COUNT(*) AS evaluated,
            AVG(o.return_pct) AS avg_return,
            AVG(o.benchmark_return_pct) AS avg_benchmark_return,
            AVG(o.excess_return_pct) AS avg_excess_return,
            AVG(o.max_drawdown_pct) AS avg_max_drawdown,
            AVG(o.annualized_volatility_pct) AS avg_annualized_volatility,
            AVG(o.sharpe_ratio) AS avg_sharpe_ratio,
            SUM(CASE WHEN o.return_pct > 0 THEN 1 ELSE 0 END) AS positive_count,
            SUM(CASE WHEN r.stance IN ('BUY','HOLD','SELL','REDUCE','AVOID') THEN 1 ELSE 0 END) AS scored_count,
            SUM(CASE WHEN (r.stance IN ('BUY','HOLD') AND o.return_pct > 0)
                       OR (r.stance IN ('SELL','REDUCE','AVOID') AND o.return_pct < 0)
                     THEN 1 ELSE 0 END) AS correct_count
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


def extract_structured_predictions(response_text: str, allowed_symbols) -> list[dict]:
    """Extract only valid, explicitly allowed DSE symbols from a model's JSON response."""
    allowed = {str(s).strip().upper() for s in (allowed_symbols or []) if str(s).strip()}
    if not allowed:
        return []
    raw = str(response_text or "").strip()
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end <= start:
        return []
    try:
        payload = json.loads(raw[start:end + 1])
    except (TypeError, ValueError):
        return []
    predictions = payload.get("predictions", []) if isinstance(payload, dict) else []
    output, seen = [], set()
    if not isinstance(predictions, list):
        return output
    for item in predictions:
        if not isinstance(item, dict):
            continue
        symbol = str(item.get("symbol", "")).strip().upper()
        if symbol not in allowed or symbol in seen:
            continue
        try:
            rank = max(1, int(item.get("rank", len(output) + 1)))
        except (TypeError, ValueError):
            rank = len(output) + 1
        stance = str(item.get("stance", "WATCH")).upper()
        if stance not in {"BUY", "HOLD", "WATCH", "AVOID", "REDUCE", "SELL"}:
            stance = "WATCH"
        remark = str(item.get("reason", item.get("remark", "")))[:300]
        output.append({"symbol": symbol, "rank": rank, "stance": stance, "remark": f"{stance}: {remark}"})
        seen.add(symbol)
    return output


def personal_trading_summary() -> dict:
    """Summarise realised personal trade history using the same weighted-average cost convention as db.compute_holdings."""
    transactions = db.list_transactions()
    states = {}
    realised = []
    buy_count = sell_count = unmatched_sell_events = 0
    turnover = 0.0

    def parse_day(value):
        try:
            return date.fromisoformat(str(value)[:10])
        except (TypeError, ValueError):
            return None

    for tx in transactions:
        symbol = str(tx.get("symbol", "")).upper()
        side = str(tx.get("side", "")).upper()
        qty = float(tx.get("quantity") or 0)
        price = float(tx.get("price") or 0)
        fees = float(tx.get("fees") or 0)
        trade_day = parse_day(tx.get("trade_date"))
        if not symbol or qty <= 0 or price <= 0 or side not in {"BUY", "SELL"}:
            continue
        state = states.setdefault(symbol, {"qty": 0.0, "cost": 0.0, "date_qty_sum": 0.0})
        turnover += qty * price
        if side == "BUY":
            buy_count += 1
            state["qty"] += qty
            state["cost"] += qty * price + fees
            if trade_day:
                state["date_qty_sum"] += trade_day.toordinal() * qty
        else:
            sell_count += 1
            if state["qty"] <= 0:
                unmatched_sell_events += 1
                continue
            sell_qty = min(qty, state["qty"])
            avg_cost = state["cost"] / state["qty"]
            cost_out = avg_cost * sell_qty
            fee_alloc = fees * (sell_qty / qty)
            proceeds = sell_qty * price - fee_alloc
            pnl = proceeds - cost_out
            avg_buy_day = (
                date.fromordinal(int(state["date_qty_sum"] / state["qty"]))
                if state["qty"] > 0 and state["date_qty_sum"] > 0 else None
            )
            holding_days = (trade_day - avg_buy_day).days if trade_day and avg_buy_day and trade_day >= avg_buy_day else None
            realised.append({"symbol": symbol, "realized_pl": round(pnl, 2), "holding_days": holding_days})
            if state["qty"] > 0:
                state["qty"] -= sell_qty
                state["cost"] -= cost_out
                state["date_qty_sum"] *= (state["qty"] / (state["qty"] + sell_qty)) if state["qty"] + sell_qty > 0 else 0
                if state["qty"] <= 1e-9:
                    state.update({"qty": 0.0, "cost": 0.0, "date_qty_sum": 0.0})

    wins = [x for x in realised if x["realized_pl"] > 0]
    losses = [x for x in realised if x["realized_pl"] < 0]
    holding_days = [x["holding_days"] for x in realised if x["holding_days"] is not None]
    by_symbol = {}
    for item in realised:
        entry = by_symbol.setdefault(item["symbol"], {"closed_sells": 0, "realized_pl": 0.0, "wins": 0})
        entry["closed_sells"] += 1
        entry["realized_pl"] += item["realized_pl"]
        entry["wins"] += int(item["realized_pl"] > 0)
    return {
        "buy_transactions": buy_count,
        "sell_transactions": sell_count,
        "unmatched_sell_events": unmatched_sell_events,
        "closed_sell_events": len(realised),
        "winning_sell_events": len(wins),
        "losing_sell_events": len(losses),
        "directional_win_rate_pct": round(len(wins) / len(realised) * 100, 2) if realised else None,
        "total_realized_pl_bdt": round(sum(x["realized_pl"] for x in realised), 2),
        "average_realized_pl_bdt": round(sum(x["realized_pl"] for x in realised) / len(realised), 2) if realised else None,
        "average_win_bdt": round(sum(x["realized_pl"] for x in wins) / len(wins), 2) if wins else None,
        "average_loss_bdt": round(sum(x["realized_pl"] for x in losses) / len(losses), 2) if losses else None,
        "average_holding_days": round(sum(holding_days) / len(holding_days), 1) if holding_days else None,
        "gross_turnover_bdt": round(turnover, 2),
        "by_symbol": {
            symbol: {**values, "realized_pl": round(values["realized_pl"], 2)}
            for symbol, values in by_symbol.items()
        },
        "method": "Weighted-average cost from recorded transactions; realised sell events are not necessarily independent trades.",
    }


def historical_pattern_insights() -> list[dict]:
    """Describe how saved recommendation evidence buckets have performed; no predictive claim."""
    init_intelligence_schema()
    with db.get_conn() as conn:
        rows = conn.execute(
            """SELECT r.strategy,r.stance,r.evidence_json,o.horizon_sessions,
                      o.return_pct,o.excess_return_pct
               FROM recommendation_ledger r
               JOIN recommendation_outcomes o ON o.recommendation_id=r.id"""
        ).fetchall()
    groups = {}
    for row in rows:
        try:
            evidence = json.loads(row.get("evidence_json") or "[]")
        except (TypeError, ValueError):
            evidence = []
        if isinstance(evidence, list):
            source = evidence[0] if evidence and isinstance(evidence[0], dict) else {}
        elif isinstance(evidence, dict):
            source = evidence.get("score_row", evidence)
        else:
            source = {}
        if not isinstance(source, dict):
            source = {}
        technical = source.get("technical") if isinstance(source.get("technical"), dict) else {}
        features = {
            "Technical Score": source.get("Technical Score", source.get("technical_score")),
            "Fundamental Score": source.get("Fundamental Score", source.get("fundamental_score")),
            "Combined Score": source.get("Combined", source.get("combined_score")),
            "RSI": technical.get("rsi", source.get("RSI", source.get("rsi"))),
            "Volume Ratio": technical.get("volume_ratio", source.get("Volume Ratio", source.get("volume_ratio"))),
            "20-Session Return": technical.get("return_20", source.get("20-Session Return", source.get("return_20"))),
        }
        for feature, raw_value in features.items():
            try:
                value = float(raw_value)
                if not math.isfinite(value):
                    continue
            except (TypeError, ValueError):
                continue
            if feature == "RSI":
                bucket = "Oversold (<30)" if value < 30 else "Weak (30–45)" if value < 45 else "Neutral (45–60)" if value < 60 else "Strong (60–70)" if value < 70 else "Overbought (≥70)"
            elif feature == "Volume Ratio":
                bucket = "Low (<0.8x)" if value < 0.8 else "Normal (0.8–1.2x)" if value <= 1.2 else "High (>1.2x)"
            elif feature == "20-Session Return":
                bucket = "Negative" if value < 0 else "Positive" if value > 0 else "Flat"
            else:
                bucket = "Low (<40)" if value < 40 else "Developing (40–60)" if value < 60 else "Strong (60–80)" if value < 80 else "High (≥80)"
            key = (row["strategy"], row["horizon_sessions"], feature, bucket)
            item = groups.setdefault(key, {"n": 0, "returns": [], "excess": [], "correct": 0, "scored": 0})
            ret = row.get("return_pct")
            if ret is None:
                continue
            ret = float(ret)
            item["n"] += 1
            item["returns"].append(ret)
            if row.get("excess_return_pct") is not None:
                item["excess"].append(float(row["excess_return_pct"]))
            stance = str(row.get("stance", "WATCH")).upper()
            if stance in {"BUY", "HOLD", "SELL", "REDUCE", "AVOID"}:
                item["scored"] += 1
                if (stance in {"BUY", "HOLD"} and ret > 0) or (stance in {"SELL", "REDUCE", "AVOID"} and ret < 0):
                    item["correct"] += 1
    output = []
    for (strategy, horizon, feature, bucket), item in groups.items():
        output.append({
            "strategy": strategy,
            "horizon_sessions": horizon,
            "feature": feature,
            "bucket": bucket,
            "sample_count": item["n"],
            "average_return_pct": round(sum(item["returns"]) / item["n"], 3),
            "average_excess_return_pct": round(sum(item["excess"]) / len(item["excess"]), 3) if item["excess"] else None,
            "directional_accuracy_pct": round(item["correct"] / item["scored"] * 100, 1) if item["scored"] else None,
        })
    return sorted(output, key=lambda x: (x["strategy"], x["horizon_sessions"], x["feature"], x["bucket"]))
