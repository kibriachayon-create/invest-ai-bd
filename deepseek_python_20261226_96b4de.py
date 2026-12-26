# db.py
import os
import sqlite3
from contextlib import contextmanager
from datetime import date
from typing import Optional

DB_PATH = os.getenv("INVEST_DB_PATH", "invest_ai.db")


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    with get_conn() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol TEXT NOT NULL,
            side TEXT NOT NULL CHECK(side IN ('BUY','SELL')),
            trade_date TEXT NOT NULL,
            price REAL NOT NULL,
            quantity REAL NOT NULL,
            fees REAL DEFAULT 0,
            note TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS watchlist (
            symbol TEXT PRIMARY KEY,
            target_price REAL,
            reason TEXT,
            added_date TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            snap_date TEXT NOT NULL,
            total_cost REAL,
            market_value REAL,
            unrealized_pl REAL,
            realized_pl REAL,
            UNIQUE(snap_date)
        );
        """)


def add_transaction(symbol, side, trade_date, price, quantity, fees=0.0, note=""):
    with get_conn() as conn:
        cur = conn.execute(
            """INSERT INTO transactions
               (symbol, side, trade_date, price, quantity, fees, note)
               VALUES (?,?,?,?,?,?,?)""",
            (symbol.upper(), side.upper(), trade_date, price, quantity, fees, note),
        )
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
        return [dict(r) for r in rows]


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
        rows = conn.execute(
            "SELECT * FROM watchlist ORDER BY added_date DESC"
        ).fetchall()
        return [dict(r) for r in rows]


def compute_holdings():
    """Weighted-average cost. Fees add to buy cost / reduce sell proceeds."""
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
        out.append(
            {
                "symbol": sym,
                "quantity": round(s["qty"], 4),
                "avg_cost": round(avg, 4),
                "total_cost": round(s["cost"], 2),
                "realized_pl": round(s["realized"], 2),
            }
        )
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
        rows = conn.execute(
            "SELECT snap_date, market_value FROM snapshots ORDER BY snap_date"
        ).fetchall()
        return [dict(r) for r in rows]