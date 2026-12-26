# db.py
import os
import json
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from zoneinfo import ZoneInfo
from typing import Optional

try:
    import streamlit as st
except Exception:
    st = None

DHAKA = ZoneInfo("Asia/Dhaka")


def today_dhaka():
    return datetime.now(DHAKA).date()


def now_dhaka_str():
    return datetime.now(DHAKA).strftime("%Y-%m-%d %H:%M:%S")


def _secret(name, default=""):
    try:
        if st is not None:
            return st.secrets.get(name, default) or default
    except Exception:
        pass
    return os.getenv(name, default)


DATABASE_URL = str(_secret("DATABASE_URL", "")).strip()
IS_POSTGRES = DATABASE_URL.startswith(("postgres://", "postgresql://"))
DB_PATH = os.getenv("INVEST_DB_PATH", "invest_ai.db")


def _json_default(o):
    if isinstance(o, (datetime, date)):
        return o.isoformat()
    return str(o)


class _Cursor:
    def __init__(self, cur, is_pg):
        self._cur = cur
        self._is_pg = is_pg

    def fetchall(self):
        rows = self._cur.fetchall()
        return [dict(r) for r in rows]

    def fetchone(self):
        row = self._cur.fetchone()
        return dict(row) if row else None

    @property
    def lastrowid(self):
        return getattr(self._cur, "lastrowid", None)


class _Conn:
    def __init__(self, raw, is_pg):
        self.raw = raw
        self.is_pg = is_pg

    def execute(self, sql, params=()):
        if self.is_pg:
            sql = sql.replace("?", "%s")
        cur = self.raw.cursor()
        cur.execute(sql, params)
        return _Cursor(cur, self.is_pg)

    def commit(self):
        self.raw.commit()

    def rollback(self):
        self.raw.rollback()

    def close(self):
        self.raw.close()


@contextmanager
def get_conn():
    if IS_POSTGRES:
        import psycopg2
        import psycopg2.extras
        raw = psycopg2.connect(
            DATABASE_URL,
            connect_timeout=10,
            cursor_factory=psycopg2.extras.RealDictCursor,
        )
        conn = _Conn(raw, True)
    else:
        raw = sqlite3.connect(DB_PATH, check_same_thread=False)
        raw.row_factory = sqlite3.Row
        conn = _Conn(raw, False)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    sqlite_ddl = [
        """CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol TEXT NOT NULL,
            side TEXT NOT NULL CHECK(side IN ('BUY','SELL')),
            trade_date TEXT NOT NULL,
            price REAL NOT NULL,
            quantity REAL NOT NULL,
            fees REAL DEFAULT 0,
            note TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""",
        """CREATE TABLE IF NOT EXISTS watchlist (
            symbol TEXT PRIMARY KEY,
            target_price REAL,
            reason TEXT,
            added_date TEXT DEFAULT CURRENT_TIMESTAMP
        )""",
        """CREATE TABLE IF NOT EXISTS snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            snap_date TEXT NOT NULL,
            total_cost REAL,
            market_value REAL,
            unrealized_pl REAL,
            realized_pl REAL,
            UNIQUE(snap_date)
        )""",
        """CREATE TABLE IF NOT EXISTS ai_predictions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pred_date TEXT NOT NULL,
            model TEXT NOT NULL,
            rank INTEGER,
            symbol TEXT NOT NULL,
            remark TEXT,
            run_id INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(pred_date, model, symbol)
        )""",
        """CREATE TABLE IF NOT EXISTS ai_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_at TEXT DEFAULT CURRENT_TIMESTAMP,
            models TEXT,
            rows_sent INTEGER,
            note TEXT
        )""",
        """CREATE TABLE IF NOT EXISTS technical_ranking_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_at TEXT NOT NULL,
            ranking_method TEXT,
            selected_count INTEGER,
            successful_count INTEGER,
            diagnostics_json TEXT,
            diagnostic_rows_json TEXT,
            ranking_json TEXT
        )""",
        """CREATE TABLE IF NOT EXISTS ownership_scan_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_at TEXT NOT NULL,
            company_count INTEGER,
            rows_count INTEGER,
            results_json TEXT
        )""",
        """CREATE TABLE IF NOT EXISTS ai_advice_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_at TEXT NOT NULL,
            symbol TEXT NOT NULL,
            model TEXT,
            action TEXT,
            confidence TEXT,
            score REAL,
            advice_text TEXT,
            raw_json TEXT
        )""",
    ]

    pg_ddl = [
        """CREATE TABLE IF NOT EXISTS transactions (
            id SERIAL PRIMARY KEY,
            symbol TEXT NOT NULL,
            side TEXT NOT NULL CHECK(side IN ('BUY','SELL')),
            trade_date TEXT NOT NULL,
            price DOUBLE PRECISION NOT NULL,
            quantity DOUBLE PRECISION NOT NULL,
            fees DOUBLE PRECISION DEFAULT 0,
            note TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""",
        """CREATE TABLE IF NOT EXISTS watchlist (
            symbol TEXT PRIMARY KEY,
            target_price DOUBLE PRECISION,
            reason TEXT,
            added_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""",
        """CREATE TABLE IF NOT EXISTS snapshots (
            id SERIAL PRIMARY KEY,
            snap_date TEXT NOT NULL,
            total_cost DOUBLE PRECISION,
            market_value DOUBLE PRECISION,
            unrealized_pl DOUBLE PRECISION,
            realized_pl DOUBLE PRECISION,
            UNIQUE(snap_date)
        )""",
        """CREATE TABLE IF NOT EXISTS ai_predictions (
            id SERIAL PRIMARY KEY,
            pred_date TEXT NOT NULL,
            model TEXT NOT NULL,
            rank INTEGER,
            symbol TEXT NOT NULL,
            remark TEXT,
            run_id INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(pred_date, model, symbol)
        )""",
        """CREATE TABLE IF NOT EXISTS ai_runs (
            id SERIAL PRIMARY KEY,
            run_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            models TEXT,
            rows_sent INTEGER,
            note TEXT
        )""",
        """CREATE TABLE IF NOT EXISTS technical_ranking_runs (
            id SERIAL PRIMARY KEY,
            run_at TEXT NOT NULL,
            ranking_method TEXT,
            selected_count INTEGER,
            successful_count INTEGER,
            diagnostics_json TEXT,
            diagnostic_rows_json TEXT,
            ranking_json TEXT
        )""",
        """CREATE TABLE IF NOT EXISTS ownership_scan_runs (
            id SERIAL PRIMARY KEY,
            run_at TEXT NOT NULL,
            company_count INTEGER,
            rows_count INTEGER,
            results_json TEXT
        )""",
        """CREATE TABLE IF NOT EXISTS ai_advice_runs (
            id SERIAL PRIMARY KEY,
            run_at TEXT NOT NULL,
            symbol TEXT NOT NULL,
            model TEXT,
            action TEXT,
            confidence TEXT,
            score DOUBLE PRECISION,
            advice_text TEXT,
            raw_json TEXT
        )""",
    ]

    with get_conn() as conn:
        for stmt in (pg_ddl if IS_POSTGRES else sqlite_ddl):
            conn.execute(stmt)


# ---------- transactions ----------

def add_transaction(symbol, side, trade_date, price, quantity, fees=0.0, note=""):
    sql = """INSERT INTO transactions
             (symbol, side, trade_date, price, quantity, fees, note)
             VALUES (?,?,?,?,?,?,?)"""
    params = (symbol.upper(), side.upper(), trade_date, price, quantity, fees, note)
    with get_conn() as conn:
        if IS_POSTGRES:
            row = conn.execute(sql + " RETURNING id", params).fetchone()
            return row["id"] if row else None
        cur = conn.execute(sql, params)
        return cur.lastrowid


def list_transactions(symbol: Optional[str] = None):
    with get_conn() as conn:
        if symbol:
            rows = conn.execute(
                "SELECT * FROM transactions WHERE symbol=? ORDER BY trade_date, id",
                (symbol.upper(),),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM transactions ORDER BY trade_date, id"
            ).fetchall()
        return rows


def delete_transaction(tx_id: int):
    with get_conn() as conn:
        conn.execute("DELETE FROM transactions WHERE id=?", (tx_id,))


# ---------- watchlist ----------

def add_watch(symbol, target_price=None, reason=""):
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO watchlist (symbol, target_price, reason)
               VALUES (?,?,?)
               ON CONFLICT(symbol) DO UPDATE SET
                 target_price=excluded.target_price,
                 reason=excluded.reason""",
            (symbol.upper(), target_price, reason),
        )


def remove_watch(symbol: str):
    with get_conn() as conn:
        conn.execute("DELETE FROM watchlist WHERE symbol=?", (symbol.upper(),))


def list_watch():
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM watchlist ORDER BY added_date DESC"
        ).fetchall()


# ---------- holdings / portfolio ----------

def compute_holdings():
    txs = list_transactions()
    state = {}
    for t in txs:
        sym = t["symbol"]
        qty = float(t["quantity"])
        price = float(t["price"])
        fees = float(t["fees"] or 0)
        s = state.setdefault(sym, {"qty": 0.0, "cost": 0.0, "realized": 0.0})
        if t["side"] == "BUY":
            s["qty"] += qty
            s["cost"] += qty * price + fees
        else:
            sell_qty = min(qty, s["qty"]) if s["qty"] > 0 else qty
            avg = (s["cost"] / s["qty"]) if s["qty"] > 0 else 0.0
            proceeds = sell_qty * price - fees
            cost_out = avg * sell_qty
            s["realized"] += proceeds - cost_out
            s["qty"] -= sell_qty
            s["cost"] -= cost_out
            if s["qty"] <= 1e-9:
                s["qty"] = 0.0
                s["cost"] = 0.0
    out = []
    for sym, s in state.items():
        avg = (s["cost"] / s["qty"]) if s["qty"] > 0 else 0.0
        out.append({
            "symbol": sym,
            "quantity": round(s["qty"], 4),
            "avg_cost": round(avg, 4),
            "total_cost": round(s["cost"], 2),
            "realized_pl": round(s["realized"], 2),
        })
    return out


def portfolio_summary(price_lookup: dict) -> dict:
    holdings = compute_holdings()
    rows = []
    total_cost = 0.0
    total_mv = 0.0
    total_realized = 0.0
    for h in holdings:
        sym = h["symbol"]
        price = price_lookup.get(sym)
        mv = (price * h["quantity"]) if price else None
        upl = (mv - h["total_cost"]) if mv is not None else None
        rows.append({**h, "price": price, "market_value": mv, "unrealized_pl": upl})
        total_cost += h["total_cost"]
        total_realized += h["realized_pl"]
        if mv is not None:
            total_mv += mv
    return {
        "rows": rows,
        "total_cost": round(total_cost, 2),
        "total_market_value": round(total_mv, 2),
        "total_unrealized_pl": round(total_mv - total_cost, 2) if total_mv else None,
        "total_realized_pl": round(total_realized, 2),
        "position_count": len(rows),
    }


def save_snapshot(summary: dict):
    today = today_dhaka().isoformat()
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO snapshots (snap_date, total_cost, market_value, unrealized_pl, realized_pl)
               VALUES (?,?,?,?,?)
               ON CONFLICT(snap_date) DO UPDATE SET
                 total_cost=excluded.total_cost,
                 market_value=excluded.market_value,
                 unrealized_pl=excluded.unrealized_pl,
                 realized_pl=excluded.realized_pl""",
            (
                today,
                summary["total_cost"],
                summary["total_market_value"],
                summary["total_unrealized_pl"],
                summary["total_realized_pl"],
            ),
        )


def equity_curve():
    with get_conn() as conn:
        return conn.execute(
            "SELECT snap_date, market_value FROM snapshots ORDER BY snap_date"
        ).fetchall()


# ---------- AI predictions / runs ----------

def save_ai_run(models="", rows_sent=0, note=""):
    with get_conn() as conn:
        if IS_POSTGRES:
            row = conn.execute(
                "INSERT INTO ai_runs (models, rows_sent, note) VALUES (?,?,?) RETURNING id",
                (models, rows_sent, note),
            ).fetchone()
            return row["id"] if row else None
        cur = conn.execute(
            "INSERT INTO ai_runs (models, rows_sent, note) VALUES (?,?,?)",
            (models, rows_sent, note),
        )
        return cur.lastrowid


def save_ai_predictions(pred_date, rows, run_id=None):
    if not rows:
        return 0
    models = sorted({str(r.get("model")) for r in rows if r.get("model")})
    with get_conn() as conn:
        for m in models:
            conn.execute(
                "DELETE FROM ai_predictions WHERE pred_date=? AND model=?",
                (pred_date, m),
            )
        for r in rows:
            params = (
                pred_date,
                r.get("model"),
                r.get("rank"),
                str(r.get("symbol", "")).upper(),
                str(r.get("remark", ""))[:400],
                run_id,
            )
            if IS_POSTGRES:
                conn.execute(
                    """INSERT INTO ai_predictions
                       (pred_date, model, rank, symbol, remark, run_id)
                       VALUES (?,?,?,?,?,?)
                       ON CONFLICT (pred_date, model, symbol) DO NOTHING""",
                    params,
                )
            else:
                conn.execute(
                    """INSERT OR IGNORE INTO ai_predictions
                       (pred_date, model, rank, symbol, remark, run_id)
                       VALUES (?,?,?,?,?,?)""",
                    params,
                )
    return len(rows)


def list_ai_predictions(pred_date=None):
    with get_conn() as conn:
        if pred_date:
            rows = conn.execute(
                "SELECT * FROM ai_predictions WHERE pred_date=? ORDER BY model, rank",
                (pred_date,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM ai_predictions ORDER BY pred_date DESC, model, rank"
            ).fetchall()
        return rows


def list_ai_runs():
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM ai_runs ORDER BY run_at DESC"
        ).fetchall()


# ---------- technical ranking runs ----------

def save_technical_ranking_run(
    run_at,
    ranking_method,
    selected_count,
    successful_count,
    diagnostics,
    diagnostic_rows,
    ranking_df,
):
    ranking_json = "[]"
    try:
        if ranking_df is not None and getattr(ranking_df, "empty", True) is False:
            ranking_json = ranking_df.to_json(
                orient="records", date_format="iso", default_handler=str
            )
    except Exception:
        ranking_json = "[]"
    diagnostics_json = json.dumps(
        diagnostics or {}, default=_json_default, ensure_ascii=False
    )
    diag_rows_json = json.dumps(
        diagnostic_rows or [], default=_json_default, ensure_ascii=False
    )
    params = (
        run_at,
        ranking_method,
        int(selected_count or 0),
        int(successful_count or 0),
        diagnostics_json,
        diag_rows_json,
        ranking_json,
    )
    with get_conn() as conn:
        if IS_POSTGRES:
            row = conn.execute(
                """INSERT INTO technical_ranking_runs
                   (run_at, ranking_method, selected_count, successful_count,
                    diagnostics_json, diagnostic_rows_json, ranking_json)
                   VALUES (?,?,?,?,?,?,?) RETURNING id""",
                params,
            ).fetchone()
            return row["id"] if row else None
        cur = conn.execute(
            """INSERT INTO technical_ranking_runs
               (run_at, ranking_method, selected_count, successful_count,
                diagnostics_json, diagnostic_rows_json, ranking_json)
               VALUES (?,?,?,?,?,?,?)""",
            params,
        )
        return cur.lastrowid


def get_latest_technical_ranking_run():
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM technical_ranking_runs ORDER BY id DESC LIMIT 1"
        ).fetchone()


def get_technical_ranking_run_by_id(run_id):
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM technical_ranking_runs WHERE id=?", (run_id,)
        ).fetchone()


def list_technical_ranking_runs(limit=15):
    with get_conn() as conn:
        return conn.execute(
            f"""SELECT id, run_at, ranking_method, selected_count, successful_count
                FROM technical_ranking_runs
                ORDER BY id DESC LIMIT {int(limit)}"""
        ).fetchall()


# ---------- ownership scan runs ----------

def save_ownership_scan_run(run_at, company_count, rows_count, ownership_df):
    results_json = "[]"
    try:
        if ownership_df is not None and getattr(ownership_df, "empty", True) is False:
            results_json = ownership_df.to_json(
                orient="records", date_format="iso", default_handler=str
            )
    except Exception:
        results_json = "[]"
    params = (run_at, int(company_count or 0), int(rows_count or 0), results_json)
    with get_conn() as conn:
        if IS_POSTGRES:
            row = conn.execute(
                """INSERT INTO ownership_scan_runs
                   (run_at, company_count, rows_count, results_json)
                   VALUES (?,?,?,?) RETURNING id""",
                params,
            ).fetchone()
            return row["id"] if row else None
        cur = conn.execute(
            """INSERT INTO ownership_scan_runs
               (run_at, company_count, rows_count, results_json)
               VALUES (?,?,?,?)""",
            params,
        )
        return cur.lastrowid


def get_latest_ownership_scan_run():
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM ownership_scan_runs ORDER BY id DESC LIMIT 1"
        ).fetchone()


def get_ownership_scan_run_by_id(run_id):
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM ownership_scan_runs WHERE id=?", (run_id,)
        ).fetchone()


def list_ownership_scan_runs(limit=15):
    with get_conn() as conn:
        return conn.execute(
            f"""SELECT id, run_at, company_count, rows_count
                FROM ownership_scan_runs
                ORDER BY id DESC LIMIT {int(limit)}"""
        ).fetchall()


# ---------- AI advice (persistent, timestamped) ----------

def save_ai_advice(
    run_at,
    symbol,
    model,
    action,
    confidence,
    score,
    advice_text,
    raw_json="",
):
    params = (
        run_at,
        str(symbol).upper(),
        model,
        action,
        confidence,
        score,
        advice_text,
        raw_json,
    )
    with get_conn() as conn:
        if IS_POSTGRES:
            row = conn.execute(
                """INSERT INTO ai_advice_runs
                   (run_at, symbol, model, action, confidence, score, advice_text, raw_json)
                   VALUES (?,?,?,?,?,?,?,?) RETURNING id""",
                params,
            ).fetchone()
            return row["id"] if row else None
        cur = conn.execute(
            """INSERT INTO ai_advice_runs
               (run_at, symbol, model, action, confidence, score, advice_text, raw_json)
               VALUES (?,?,?,?,?,?,?,?)""",
            params,
        )
        return cur.lastrowid


def get_latest_ai_advice(symbol=None):
    with get_conn() as conn:
        if symbol:
            return conn.execute(
                """SELECT * FROM ai_advice_runs
                   WHERE symbol=?
                   ORDER BY id DESC LIMIT 1""",
                (str(symbol).upper(),),
            ).fetchone()
        return conn.execute(
            "SELECT * FROM ai_advice_runs ORDER BY id DESC LIMIT 1"
        ).fetchone()


def list_ai_advice(symbol=None, limit=20):
    with get_conn() as conn:
        if symbol:
            return conn.execute(
                f"""SELECT id, run_at, symbol, model, action, confidence, score
                    FROM ai_advice_runs
                    WHERE symbol=?
                    ORDER BY id DESC LIMIT {int(limit)}""",
                (str(symbol).upper(),),
            ).fetchall()
        return conn.execute(
            f"""SELECT id, run_at, symbol, model, action, confidence, score
                FROM ai_advice_runs
                ORDER BY id DESC LIMIT {int(limit)}"""
        ).fetchall()
