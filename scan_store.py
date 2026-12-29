"""Persistent scan history using the repository's configured SQLite/Postgres connection."""
from __future__ import annotations
import json
import uuid
from datetime import datetime, timezone
import pandas as pd
import db


def init_scan_store():
    with db.get_conn() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS investment_scan_runs (
            run_id TEXT PRIMARY KEY, scan_at TEXT NOT NULL, scoring_version TEXT NOT NULL,
            config_json TEXT NOT NULL, counts_json TEXT NOT NULL)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS investment_pick_explanations (
            run_id TEXT NOT NULL, symbol TEXT NOT NULL, provider TEXT NOT NULL,
            explanation_json TEXT NOT NULL, created_at TEXT NOT NULL,
            PRIMARY KEY (run_id, symbol))""")
        conn.execute("""CREATE TABLE IF NOT EXISTS investment_scan_jobs (
            scan_key TEXT PRIMARY KEY, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            status TEXT NOT NULL, universe_json TEXT NOT NULL, config_json TEXT NOT NULL)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS investment_scan_checkpoints (
            scan_key TEXT NOT NULL, symbol TEXT NOT NULL, status TEXT NOT NULL,
            payload_json TEXT NOT NULL, updated_at TEXT NOT NULL,
            PRIMARY KEY (scan_key, symbol))""")
        conn.execute("""CREATE TABLE IF NOT EXISTS investment_scan_results (
            run_id TEXT NOT NULL, symbol TEXT NOT NULL, rank INTEGER, combined_score DOUBLE PRECISION,
            eligible INTEGER NOT NULL, payload_json TEXT NOT NULL,
            PRIMARY KEY (run_id, symbol))""")


def save_scan(rows, counts, config=None, scoring_version="1.0"):
    init_scan_store()
    run_id=uuid.uuid4().hex
    stamp=datetime.now(timezone.utc).isoformat()
    with db.get_conn() as conn:
        conn.execute("INSERT INTO investment_scan_runs (run_id,scan_at,scoring_version,config_json,counts_json) VALUES (?,?,?,?,?)",
                     (run_id,stamp,scoring_version,json.dumps(config or {},default=str),json.dumps(counts or {},default=str)))
        for row in rows:
            conn.execute("INSERT INTO investment_scan_results (run_id,symbol,rank,combined_score,eligible,payload_json) VALUES (?,?,?,?,?,?)",
                         (run_id,str(row.get("symbol","")),row.get("rank"),row.get("combined_score"),1 if row.get("eligible") else 0,json.dumps(row,default=str)))
    return run_id


def latest_scan():
    init_scan_store()
    with db.get_conn() as conn:
        run=conn.execute("SELECT * FROM investment_scan_runs ORDER BY scan_at DESC LIMIT 1").fetchone()
        if not run: return None, pd.DataFrame()
        rows=conn.execute("SELECT payload_json FROM investment_scan_results WHERE run_id=? ORDER BY CASE WHEN rank IS NULL THEN 1 ELSE 0 END, rank ASC, symbol ASC", (run["run_id"],)).fetchall()
    data=[json.loads(x["payload_json"]) for x in rows]
    return run,pd.DataFrame(data)


def scan_history(limit=20):
    init_scan_store()
    with db.get_conn() as conn:
        return conn.execute("SELECT * FROM investment_scan_runs ORDER BY scan_at DESC LIMIT ?",(int(limit),)).fetchall()


def save_explanations(run_id, provider, explanations):
    init_scan_store()
    stamp=datetime.now(timezone.utc).isoformat()
    with db.get_conn() as conn:
        for item in explanations:
            conn.execute("INSERT INTO investment_pick_explanations (run_id,symbol,provider,explanation_json,created_at) VALUES (?,?,?,?,?) ON CONFLICT (run_id,symbol) DO UPDATE SET provider=excluded.provider, explanation_json=excluded.explanation_json, created_at=excluded.created_at",
                         (run_id,str(item.get("symbol","")),str(provider),json.dumps(item,default=str),stamp))


def start_scan_job(scan_key, universe, config=None):
    init_scan_store()
    stamp=datetime.now(timezone.utc).isoformat()
    with db.get_conn() as conn:
        conn.execute(
            "INSERT INTO investment_scan_jobs (scan_key,created_at,updated_at,status,universe_json,config_json) VALUES (?,?,?,?,?,?) "
            "ON CONFLICT (scan_key) DO UPDATE SET updated_at=excluded.updated_at,status='running'",
            (scan_key,stamp,stamp,"running",json.dumps(universe),json.dumps(config or {},default=str))
        )


def save_checkpoint(scan_key, symbol, status, payload):
    init_scan_store()
    stamp=datetime.now(timezone.utc).isoformat()
    with db.get_conn() as conn:
        conn.execute(
            "INSERT INTO investment_scan_checkpoints (scan_key,symbol,status,payload_json,updated_at) VALUES (?,?,?,?,?) "
            "ON CONFLICT (scan_key,symbol) DO UPDATE SET status=excluded.status,payload_json=excluded.payload_json,updated_at=excluded.updated_at",
            (scan_key,symbol,status,json.dumps(payload,default=str),stamp)
        )


def load_checkpoints(scan_key):
    init_scan_store()
    with db.get_conn() as conn:
        rows=conn.execute("SELECT symbol,status,payload_json FROM investment_scan_checkpoints WHERE scan_key=?",(scan_key,)).fetchall()
    return {r["symbol"]:{"status":r["status"],"payload":json.loads(r["payload_json"])} for r in rows}


def finish_scan_job(scan_key, status="completed"):
    stamp=datetime.now(timezone.utc).isoformat()
    with db.get_conn() as conn:
        conn.execute("UPDATE investment_scan_jobs SET status=?,updated_at=? WHERE scan_key=?",(status,stamp,scan_key))


def latest_incomplete_scan_job():
    init_scan_store()
    with db.get_conn() as conn:
        return conn.execute("SELECT * FROM investment_scan_jobs WHERE status='running' ORDER BY updated_at DESC LIMIT 1").fetchone()
