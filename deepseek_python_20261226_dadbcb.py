# pages/5_Portfolio.py
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from datetime import date

import db
from db import (
    init_db,
    add_transaction,
    list_transactions,
    delete_transaction,
    portfolio_summary,
    save_snapshot,
    equity_curve,
)
from risk import check_risk_rules
from ai_context import enrich_prompt

init_db()
st.set_page_config(page_title="Portfolio", layout="wide")
st.title("💼 My Portfolio")

price_lookup = st.session_state.get("price_lookup", {})

with st.expander("➕ Add transaction", expanded=False):
    with st.form("add_tx"):
        c1, c2, c3 = st.columns(3)
        symbol = c1.text_input("Symbol", "ACI").upper()
        side = c2.selectbox("Side", ["BUY", "SELL"])
        trade_date = c3.date_input("Trade date", date.today())
        c4, c5, c6 = st.columns(3)
        price = c4.number_input("Price", min_value=0.0, step=0.1)
        qty = c5.number_input("Quantity", min_value=0.0, step=1.0)
        fees = c6.number_input("Fees", min_value=0.0, step=0.1)
        note = st.text_input("Note", "")
        if st.form_submit_button("Save"):
            if symbol and price > 0 and qty > 0:
                add_transaction(
                    symbol, side, trade_date.isoformat(), price, qty, fees, note
                )
                st.success(f"Saved {side} {qty} {symbol} @ {price}")
                st.rerun()

summary = portfolio_summary(price_lookup)
st.subheader("Holdings")
if summary["rows"]:
    st.dataframe(pd.DataFrame(summary["rows"]), use_container_width=True)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total cost", f"{summary['total_cost']:,.2f}")
    c2.metric("Market value", f"{summary['total_market_value']:,.2f}")
    c3.metric("Unrealized P/L", f"{summary['total_unrealized_pl']:,.2f}")
    c4.metric("Realized P/L", f"{summary['total_realized_pl']:,.2f}")
    if st.button("📸 Save today's snapshot"):
        save_snapshot(summary)
        st.success("Snapshot saved")
else:
    st.info("No holdings yet. Add a transaction above.")

curve = equity_curve()
if len(curve) >= 2:
    st.subheader("Equity curve")
    fig = go.Figure(
        go.Scatter(
            x=[c["snap_date"] for c in curve],
            y=[c["market_value"] for c in curve],
            mode="lines+markers",
        )
    )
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
txs = list_transactions()
if txs:
    st.dataframe(pd.DataFrame(txs), use_container_width=True)
    del_id = st.number_input("Delete transaction id", min_value=0, step=1)
    if st.button("Delete"):
        delete_transaction(int(del_id))
        st.rerun()
else:
    st.info("No transactions.")

st.subheader("AI prompt with portfolio context")
if st.button("Build prompt"):
    st.code(enrich_prompt("Analyze my portfolio", price_lookup))