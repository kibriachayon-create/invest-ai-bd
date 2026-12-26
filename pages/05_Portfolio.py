import streamlit as st
import pandas as pd
import plotly.graph_objects as go
from datetime import date

import db
from risk import check_risk_rules

db.init_db()

st.set_page_config(page_title="Portfolio", layout="wide")
st.title("💼 Portfolio")
st.write("Connected to Postgres:", db.IS_POSTGRES)
price_lookup = st.session_state.get("price_lookup", {})

st.subheader("Add transaction")

c1, c2, c3, c4 = st.columns(4)
with c1:
    available_symbols = sorted(price_lookup.keys()) if price_lookup else []
    if available_symbols:
        symbol = st.selectbox("DSE symbol", available_symbols, index=0)
    else:
        symbol = st.text_input("DSE symbol (e.g. GP)").upper().strip()
        st.caption("Open the main Dashboard first to load live prices and enable symbol selection.")
with c2:
    side = st.selectbox("Action", ["BUY", "SELL"])
with c3:
    qty = st.number_input("Quantity", min_value=1, value=1, step=1)
with c4:
    price = st.number_input("Price (BDT)", min_value=0.0, value=0.0, step=0.1)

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
    k3.metric("Unrealized P/L", f"{summary['total_unrealized_pl']:,.2f}" if summary['total_unrealized_pl'] is not None else "—")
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
