import streamlit as st
import pandas as pd
import plotly.graph_objects as go
from datetime import date

import db
from risk import check_risk_rules
from bdshare import get_current_trade_data, get_last_trade_price_data

db.init_db()

st.set_page_config(page_title="Portfolio", layout="wide")
st.title("💼 Portfolio")

if db.IS_POSTGRES:
    st.caption("✅ Connected to Supabase Postgres (data persists across reboots)")
else:
    st.caption("⚠️ Using local SQLite (data will disappear on reboot)")


@st.cache_data(ttl=60, show_spinner=False)
def load_symbols_and_prices():
    """Fetch live DSE symbols/prices directly, so Portfolio works even if Dashboard wasn't opened."""
    frames = []
    for fn in (get_current_trade_data, get_last_trade_price_data):
        try:
            df = fn()
            if isinstance(df, pd.DataFrame) and not df.empty:
                df = df.copy()
                df.columns = [str(c).strip().lower().replace(" ", "_") for c in df.columns]
                sym_col = next((c for c in df.columns if "symbol" in c or "code" in c), None)
                ltp_col = next((c for c in df.columns if c in ("ltp", "close", "price", "last_trade_price")), None)
                if sym_col and ltp_col:
                    sub = df[[sym_col, ltp_col]].rename(columns={sym_col: "symbol", ltp_col: "ltp"})
                    frames.append(sub)
        except Exception:
            pass
    if not frames:
        return {}
    merged = pd.concat(frames, ignore_index=True)
    merged["symbol"] = merged["symbol"].astype(str).str.upper().str.strip()
    merged["ltp"] = pd.to_numeric(merged["ltp"], errors="coerce")
    merged = merged[merged["ltp"].notna() & (merged["ltp"] > 0)]
    merged = merged.drop_duplicates("symbol", keep="last")
    return dict(zip(merged["symbol"], merged["ltp"]))


# Use prices from main app if present; otherwise fetch directly
price_lookup = st.session_state.get("price_lookup") or {}
if not price_lookup:
    with st.spinner("Loading live DSE prices..."):
        price_lookup = load_symbols_and_prices()
        st.session_state["price_lookup"] = price_lookup

st.subheader("Add transaction")

c1, c2, c3, c4 = st.columns(4)
with c1:
    available_symbols = sorted(price_lookup.keys())
    if available_symbols:
        # Searchable dropdown: click and type 'GP' to filter
        symbol = st.selectbox(
            "DSE symbol (type to search)",
            available_symbols,
            index=0,
            help="Click the box and start typing a symbol, e.g. GP",
        )
    else:
        symbol = st.text_input("DSE symbol (e.g. GP)").upper().strip()
        st.caption("No live symbols available — enter manually.")

with c2:
    side = st.selectbox("Action", ["BUY", "SELL"])
with c3:
    qty = st.number_input("Quantity", min_value=1, value=1, step=1)
with c4:
    default_price = float(price_lookup.get(symbol, 0.0)) if symbol else 0.0
        price = st.number_input(
        "Price (BDT)",
        min_value=0.0,
        value=round(default_price, 2),
        step=0.1,
        key=f"price_{symbol}",
    )

fees = st.number_input("Fees (optional)", min_value=0.0, value=0.0, step=0.1)
trade_date = st.date_input("Trade date", date.today())
note = st.text_input("Note (optional)")

if st.button("Save transaction", type="primary"):
    if not symbol:
        st.error("Enter a symbol")
    elif price <= 0:
        st.error("Price must be > 0")
    else:
        db.add_transaction(symbol, side, trade_date.isoformat(), price, qty, fees, note)
        st.success(f"Saved {side} {qty} {symbol} @ {price} to database")
        st.rerun()

summary = db.portfolio_summary(price_lookup)

st.subheader("Holdings (from database)")
if summary["rows"]:
    st.dataframe(pd.DataFrame(summary["rows"]), use_container_width=True, hide_index=True)

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Total cost", f"{summary['total_cost']:,.2f}")
    k2.metric("Market value", f"{summary['total_market_value']:,.2f}")
    k3.metric(
        "Unrealized P/L",
        f"{summary['total_unrealized_pl']:,.2f}" if summary["total_unrealized_pl"] is not None else "—",
    )
    k4.metric("Realized P/L", f"{summary['total_realized_pl']:,.2f}")

    if st.button("📸 Save today's snapshot"):
        db.save_snapshot(summary)
        st.success("Snapshot saved")
else:
    st.info("No holdings yet. Add a transaction above.")

curve = db.equity_curve()
if len(curve) >= 2:
    st.subheader("Equity curve")
    fig = go.Figure(go.Scatter(
        x=[c["snap_date"] for c in curve],
        y=[c["market_value"] for c in curve],
        mode="lines+markers",
    ))
    fig.update_layout(yaxis_title="Market value", xaxis_title="Date")
    st.plotly_chart(fig, use_container_width=True)

st.subheader("Risk checks")
warnings = check_risk_rules(summary)
if warnings:
    for w in warnings:
        icon = "🛑" if w["level"] == "stop" else "⚠️"
        st.warning(f"{icon} {w['message']}")
else:
    st.success("No risk rules triggered")

st.subheader("Transaction history")
txs = db.list_transactions()
if txs:
    st.dataframe(pd.DataFrame(txs), use_container_width=True, hide_index=True)
    del_id = st.number_input("Delete transaction id", min_value=0, step=1)
    if st.button("Delete"):
        db.delete_transaction(int(del_id))
        st.rerun()
else:
    st.info("No transactions.")
