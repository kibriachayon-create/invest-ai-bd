import streamlit as st
from common import bd_functions, as_frame, get_market_snapshot
st.title("📰 Fundamentals, Company Information & News")
fns, err = bd_functions()
if err: st.error(err); st.stop()
prices, _, _, _ = get_market_snapshot()
symbols = sorted(prices.symbol.dropna().astype(str).unique()) if not prices.empty and "symbol" in prices else []
tab1, tab2, tab3 = st.tabs(["P/E & Fundamentals", "Company Details", "Market News"])
with tab1:
    try:
        pe = as_frame(fns["get_latest_pe"]())
        if pe.empty: st.info("P/E dataset currently unavailable.")
        else: st.dataframe(pe, use_container_width=True, hide_index=True); st.download_button("Download P/E data", pe.to_csv(index=False), "dse_pe_data.csv", "text/csv")
    except Exception as exc: st.warning(f"P/E data unavailable: {type(exc).__name__}: {exc}")
with tab2:
    if symbols:
        symbol = st.selectbox("Company symbol", symbols)
        if st.button("Load company details"):
            try:
                details = fns["get_company_details"](symbol)
                if isinstance(details, dict): st.json(details)
                else: st.dataframe(as_frame(details), use_container_width=True)
            except Exception as exc: st.warning(f"Company details unavailable: {type(exc).__name__}: {exc}")
    else: st.info("No symbols loaded from current feed.")
with tab3:
    if st.button("Refresh DSE news"):
        try:
            news = as_frame(fns["get_news"]())
            if news.empty: st.info("No news items returned.")
            else: st.dataframe(news, use_container_width=True, hide_index=True); st.download_button("Download news CSV", news.to_csv(index=False), "dse_news.csv", "text/csv")
        except Exception as exc: st.warning(f"News unavailable: {type(exc).__name__}: {exc}")
    else: st.caption("Select Refresh DSE news to retrieve the latest items available from BDShare.")
