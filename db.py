# db.py
import os
import sqlite3
from contextlib import contextmanager
from datetime import date
from typing import Optional

try:
    import streamlit as st
except Exception:
    st = None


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


def _safe_float(v, default=None):
    if v is None:
        return default
    try:
        f = float(v)
        if f != f:
            return default
        return f
    except Exception:
        return default


def _safe_int(v, default=0):
    if v is None:
        return default
    try:
        f = float(v)
        if f != f:
            return default
        return int(f)
    except Exception:
        return default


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
        """CREATE TABLE IF NOT EXISTS ownership_scans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            scan_date TEXT NOT NULL,
            symbol TEXT NOT NULL,
            latest_date TEXT,
            previous_date TEXT,
            director_change REAL,
            govt_change REAL,
            institute_change REAL,
            foreign_change REAL,
            public_change REAL,
            director_latest_pct REAL,
            govt_latest_pct REAL,
            institute_latest_pct REAL,
            foreign_latest_pct REAL,
            public_latest_pct REAL,
            positive_core TEXT,
            core_positive_count INTEGER,
            rank INTEGER,
            UNIQUE(scan_date, symbol)
        )""",
        """CREATE TABLE IF NOT EXISTS technical_rankings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_date TEXT NOT NULL,
            rank INTEGER,
            symbol TEXT NOT NULL,
            company TEXT,
            score REAL,
            rating TEXT,
            ltp REAL,
            traded_value REAL,
            volume REAL,
            price_source TEXT,
            rsi REAL,
            return_5d REAL,
            return_20d REAL,
            close REAL,
            latest_date TEXT,
            history_rows INTEGER,
            UNIQUE(run_date, symbol)
        )""",
        """CREATE TABLE IF NOT EXISTS watchlist_rankings (
            symbol TEXT PRIMARY KEY,
            company TEXT,
            updated_at TEXT,
            rank INTEGER,
            score REAL,
            rating TEXT,
            ltp REAL,
            traded_value REAL,
            volume REAL,
            price_source TEXT,
            rsi REAL,
            macd REAL,
            macd_signal REAL,
            sma20 REAL,
            sma50 REAL,
            ema20 REAL,
            ema50 REAL,
            volume_ratio REAL,
            return_5d REAL,
            return_20d REAL,
            volatility_20d REAL,
            close REAL,
            latest_date TEXT,
            history_rows INTEGER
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
        """CREATE TABLE IF NOT EXISTS ownership_scans (
            id SERIAL PRIMARY KEY,
            scan_date TEXT NOT NULL,
            symbol TEXT NOT NULL,
            latest_date TEXT,
            previous_date TEXT,
            director_change DOUBLE PRECISION,
            govt_change DOUBLE PRECISION,
            institute_change DOUBLE PRECISION,
            foreign_change DOUBLE PRECISION,
            public_change DOUBLE PRECISION,
            director_latest_pct DOUBLE PRECISION,
            govt_latest_pct DOUBLE PRECISION,
            institute_latest_pct DOUBLE PRECISION,
            foreign_latest_pct DOUBLE PRECISION,
            public_latest_pct DOUBLE PRECISION,
            positive_core TEXT,
            core_positive_count INTEGER,
            rank INTEGER,
            UNIQUE(scan_date, symbol)
        )""",
        """CREATE TABLE IF NOT EXISTS technical_rankings (
            id SERIAL PRIMARY KEY,
            run_date TEXT NOT NULL,
            rank INTEGER,
            symbol TEXT NOT NULL,
            company TEXT,
            score DOUBLE PRECISION,
            rating TEXT,
            ltp DOUBLE PRECISION,
            traded_value DOUBLE PRECISION,
            volume DOUBLE PRECISION,
            price_source TEXT,
            rsi DOUBLE PRECISION,
            return_5d DOUBLE PRECISION,
            return_20d DOUBLE PRECISION,
            close DOUBLE PRECISION,
            latest_date TEXT,
            history_rows INTEGER,
            UNIQUE(run_date, symbol)
        )""",
        """CREATE TABLE IF NOT EXISTS watchlist_rankings (
            symbol TEXT PRIMARY KEY,
            company TEXT,
            updated_at TEXT,
            rank INTEGER,
            score DOUBLE PRECISION,
            rating TEXT,
            ltp DOUBLE PRECISION,
            traded_value DOUBLE PRECISION,
            volume DOUBLE PRECISION,
            price_source TEXT,
            rsi DOUBLE PRECISION,
            macd DOUBLE PRECISION,
            macd_signal DOUBLE PRECISION,
            sma20 DOUBLE PRECISION,
            sma50 DOUBLE PRECISION,
            ema20 DOUBLE PRECISION,
            ema50 DOUBLE PRECISION,
            volume_ratio DOUBLE PRECISION,
            return_5d DOUBLE PRECISION,
            return_20d DOUBLE PRECISION,
            volatility_20d DOUBLE PRECISION,
            close DOUBLE PRECISION,
            latest_date TEXT,
            history_rows INTEGER
        )""",
    ]

    with get_conn() as conn:
        for stmt in (pg_ddl if IS_POSTGRES else sqlite_ddl):
            conn.execute(stmt)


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
            return conn.execute(
                "SELECT * FROM transactions WHERE symbol=? ORDER BY trade_date, id",
                (symbol.upper(),),
            ).fetchall()
        return conn.execute(
            "SELECT * FROM transactions ORDER BY trade_date, id"
        ).fetchall()


def delete_transaction(tx_id: int):
    with get_conn() as conn:
        conn.execute("DELETE FROM transactions WHERE id=?", (tx_id,))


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


def set_watchlist_symbols(symbols):
    clean = sorted({str(s).strip().upper() for s in symbols if str(s).strip()})
    with get_conn() as conn:
        conn.execute("DELETE FROM watchlist")
        for sym in clean:
            conn.execute(
                "INSERT INTO watchlist (symbol) VALUES (?) ON CONFLICT(symbol) DO NOTHING",
                (sym,),
            )
    return len(clean)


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
    today = date.today().isoformat()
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
                _safe_int(r.get("rank"), 0),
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
            return conn.execute(
                "SELECT * FROM ai_predictions WHERE pred_date=? ORDER BY model, rank",
                (pred_date,),
            ).fetchall()
        return conn.execute(
            "SELECT * FROM ai_predictions ORDER BY pred_date DESC, model, rank"
        ).fetchall()


def list_ai_runs():
    with get_conn() as conn:
        return conn.execute("SELECT * FROM ai_runs ORDER BY run_at DESC").fetchall()


def save_ownership_scan(scan_date, rows):
    if not rows:
        return 0

    with get_conn() as conn:
        conn.execute("DELETE FROM ownership_scans WHERE scan_date=?", (scan_date,))

        for r in rows:
            params = (
                scan_date,
                str(r.get("Symbol", "")).upper(),
                str(r.get("Latest date", "")),
                str(r.get("Previous date", "")),
                _safe_float(r.get("Director change")),
                _safe_float(r.get("Govt change")),
                _safe_float(r.get("Institute change")),
                _safe_float(r.get("Foreign change")),
                _safe_float(r.get("Public change")),
                _safe_float(r.get("Director latest %")),
                _safe_float(r.get("Govt latest %")),
                _safe_float(r.get("Institute latest %")),
                _safe_float(r.get("Foreign latest %")),
                _safe_float(r.get("Public latest %")),
                str(r.get("Positive core categories", "")),
                _safe_int(r.get("Core positive count"), 0),
                _safe_int(r.get("Rank"), 0),
            )

            if IS_POSTGRES:
                conn.execute(
                    """INSERT INTO ownership_scans
                       (scan_date, symbol, latest_date, previous_date,
                        director_change, govt_change, institute_change,
                        foreign_change, public_change,
                        director_latest_pct, govt_latest_pct, institute_latest_pct,
                        foreign_latest_pct, public_latest_pct,
                        positive_core, core_positive_count, rank)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                       ON CONFLICT (scan_date, symbol) DO UPDATE SET
                         latest_date=excluded.latest_date,
                         previous_date=excluded.previous_date,
                         director_change=excluded.director_change,
                         govt_change=excluded.govt_change,
                         institute_change=excluded.institute_change,
                         foreign_change=excluded.foreign_change,
                         public_change=excluded.public_change,
                         director_latest_pct=excluded.director_latest_pct,
                         govt_latest_pct=excluded.govt_latest_pct,
                         institute_latest_pct=excluded.institute_latest_pct,
                         foreign_latest_pct=excluded.foreign_latest_pct,
                         public_latest_pct=excluded.public_latest_pct,
                         positive_core=excluded.positive_core,
                         core_positive_count=excluded.core_positive_count,
                         rank=excluded.rank""",
                    params,
                )
            else:
                conn.execute(
                    """INSERT OR REPLACE INTO ownership_scans
                       (scan_date, symbol, latest_date, previous_date,
                        director_change, govt_change, institute_change,
                        foreign_change, public_change,
                        director_latest_pct, govt_latest_pct, institute_latest_pct,
                        foreign_latest_pct, public_latest_pct,
                        positive_core, core_positive_count, rank)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    params,
                )

    return len(rows)


def list_ownership_scans(scan_date=None):
    with get_conn() as conn:
        if scan_date:
            return conn.execute(
                "SELECT * FROM ownership_scans WHERE scan_date=? ORDER BY rank",
                (scan_date,),
            ).fetchall()
        return conn.execute(
            "SELECT * FROM ownership_scans ORDER BY scan_date DESC, rank"
        ).fetchall()


def latest_ownership_scan_date():
    with get_conn() as conn:
        row = conn.execute(
            "SELECT scan_date FROM ownership_scans ORDER BY scan_date DESC LIMIT 1"
        ).fetchone()
        return row["scan_date"] if row else None


def save_technical_ranking(rows, run_date=None):
    if not rows:
        return 0

    run_date = run_date or date.today().isoformat()

    with get_conn() as conn:
        conn.execute("DELETE FROM technical_rankings WHERE run_date=?", (run_date,))

        for r in rows:
            params = (
                run_date,
                _safe_int(r.get("Rank"), 0),
                str(r.get("Symbol", "")).upper(),
                str(r.get("Company", "") or ""),
                _safe_float(r.get("score")),
                str(r.get("rating", "") or ""),
                _safe_float(r.get("LTP")),
                _safe_float(r.get("Traded Value")),
                _safe_float(r.get("Volume")),
                str(r.get("Price Source", "") or ""),
                _safe_float(r.get("rsi")),
                _safe_float(r.get("return_5d")),
                _safe_float(r.get("return_20d")),
                _safe_float(r.get("close")),
                str(r.get("latest_date", "") or ""),
                _safe_int(r.get("History Rows"), 0),
            )

            if IS_POSTGRES:
                conn.execute(
                    """INSERT INTO technical_rankings
                       (run_date, rank, symbol, company, score, rating,
                        ltp, traded_value, volume, price_source,
                        rsi, return_5d, return_20d, close, latest_date, history_rows)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                       ON CONFLICT (run_date, symbol) DO UPDATE SET
                         rank=excluded.rank,
                         company=excluded.company,
                         score=excluded.score,
                         rating=excluded.rating,
                         ltp=excluded.ltp,
                         traded_value=excluded.traded_value,
                         volume=excluded.volume,
                         price_source=excluded.price_source,
                         rsi=excluded.rsi,
                         return_5d=excluded.return_5d,
                         return_20d=excluded.return_20d,
                         close=excluded.close,
                         latest_date=excluded.latest_date,
                         history_rows=excluded.history_rows""",
                    params,
                )
            else:
                conn.execute(
                    """INSERT OR REPLACE INTO technical_rankings
                       (run_date, rank, symbol, company, score, rating,
                        ltp, traded_value, volume, price_source,
                        rsi, return_5d, return_20d, close, latest_date, history_rows)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    params,
                )

    return len(rows)


def latest_technical_ranking():
    with get_conn() as conn:
        row = conn.execute(
            "SELECT run_date FROM technical_rankings ORDER BY run_date DESC LIMIT 1"
        ).fetchone()
        if not row:
            return []
        return conn.execute(
            "SELECT * FROM technical_rankings WHERE run_date=? ORDER BY rank",
            (row["run_date"],),
        ).fetchall()


def save_watchlist_rankings(rows):
    if not rows:
        return 0
    now_str = date.today().isoformat()
    with get_conn() as conn:
        for r in rows:
            params = (
                str(r.get("Symbol", "")).upper(),
                str(r.get("Company", "") or ""),
                now_str,
                _safe_int(r.get("Rank"), 0),
                _safe_float(r.get("score")),
                str(r.get("rating", "") or ""),
                _safe_float(r.get("LTP")),
                _safe_float(r.get("Traded Value")),
                _safe_float(r.get("Volume")),
                str(r.get("Price Source", "") or ""),
                _safe_float(r.get("rsi")),
                _safe_float(r.get("macd")),
                _safe_float(r.get("macd_signal")),
                _safe_float(r.get("sma20")),
                _safe_float(r.get("sma50")),
                _safe_float(r.get("ema20")),
                _safe_float(r.get("ema50")),
                _safe_float(r.get("volume_ratio")),
                _safe_float(r.get("return_5d")),
                _safe_float(r.get("return_20d")),
                _safe_float(r.get("volatility_20d")),
                _safe_float(r.get("close")),
                str(r.get("latest_date", "") or ""),
                _safe_int(r.get("History Rows"), 0),
            )
            if IS_POSTGRES:
                conn.execute(
                    """INSERT INTO watchlist_rankings
                       (symbol, company, updated_at, rank, score, rating, ltp,
                        traded_value, volume, price_source, rsi, macd, macd_signal,
                        sma20, sma50, ema20, ema50, volume_ratio, return_5d,
                        return_20d, volatility_20d, close, latest_date, history_rows)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                       ON CONFLICT (symbol) DO UPDATE SET
                         company=excluded.company,
                         updated_at=excluded.updated_at,
                         rank=excluded.rank,
                         score=excluded.score,
                         rating=excluded.rating,
                         ltp=excluded.ltp,
                         traded_value=excluded.traded_value,
                         volume=excluded.volume,
                         price_source=excluded.price_source,
                         rsi=excluded.rsi,
                         macd=excluded.macd,
                         macd_signal=excluded.macd_signal,
                         sma20=excluded.sma20,
                         sma50=excluded.sma50,
                         ema20=excluded.ema20,
                         ema50=excluded.ema50,
                         volume_ratio=excluded.volume_ratio,
                         return_5d=excluded.return_5d,
                         return_20d=excluded.return_20d,
                         volatility_20d=excluded.volatility_20d,
                         close=excluded.close,
                         latest_date=excluded.latest_date,
                         history_rows=excluded.history_rows""",
                    params,
                )
            else:
                conn.execute(
                    """INSERT OR REPLACE INTO watchlist_rankings
                       (symbol, company, updated_at, rank, score, rating, ltp,
                        traded_value, volume, price_source, rsi, macd, macd_signal,
                        sma20, sma50, ema20, ema50, volume_ratio, return_5d,
                        return_20d, volatility_20d, close, latest_date, history_rows)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    params,
                )
    return len(rows)


def list_watchlist_rankings():
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM watchlist_rankings ORDER BY score DESC"
        ).fetchall()


def _ensure_ai_advice_table():
    with get_conn() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS ai_advice (
            id TEXT PRIMARY KEY, run_at TEXT NOT NULL, symbol TEXT NOT NULL,
            model TEXT, action TEXT, confidence TEXT, score DOUBLE PRECISION,
            advice_text TEXT, raw_json TEXT)""")


def get_latest_ai_advice(symbol):
    _ensure_ai_advice_table()
    with get_conn() as conn:
        return conn.execute(
            "SELECT run_at,symbol,model,action,confidence,score,advice_text,raw_json "
            "FROM ai_advice WHERE symbol=? ORDER BY run_at DESC LIMIT 1",
            (str(symbol).upper(),)
        ).fetchone()


def save_ai_advice(run_at, symbol, model, action, confidence, score=None,
                   advice_text="", raw_json=""):
    import uuid
    _ensure_ai_advice_table()
    advice_id=uuid.uuid4().hex
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO ai_advice (id,run_at,symbol,model,action,confidence,score,advice_text,raw_json) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (advice_id,str(run_at),str(symbol).upper(),str(model),str(action),
             str(confidence),_safe_float(score),str(advice_text),str(raw_json))
        )
    return advice_id
