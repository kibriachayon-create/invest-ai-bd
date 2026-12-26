# pages/6_Watchlist.py
import pandas as pd
import streamlit as st

from db import init_db, add_watch, remove_watch, list_watch

init_db()
st.set_page_config(page_title="Watchlist", layout="wide")
st.title("👀 Watchlist")

with st.form("add_watch"):
    c1, c2, c3 = st.columns(3)
    sym = c1.text_input("Symbol").upper()
    target = c2.number_input("Target price", min_value=0.0, step=0.1)
    reason = c3.text_input("Reason")
    if st.form_submit_button("Add / update"):
        if sym:
            add_watch(sym, target or None, reason)
            st.rerun()

rows = list_watch()
if rows:
    st.dataframe(pd.DataFrame(rows), use_container_width=True)
    rm = st.selectbox("Remove symbol", [r["symbol"] for r in rows])
    if st.button("Remove"):
        remove_watch(rm)
        st.rerun()
else:
    st.info("Watchlist is empty.")