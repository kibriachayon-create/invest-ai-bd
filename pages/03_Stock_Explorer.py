import streamlit as st
import plotly.graph_objects as go
from common import get_market_snapshot, get_history, add_indicators
st.title("🔎 Stock Explorer")
prices, _, _, err = get_market_snapshot()
if err: st.error(err)
symbols = sorted(prices.symbol.dropna().astype(str).unique()) if not prices.empty and "symbol" in prices else []
if not symbols: st.warning("No symbols available from the live feed. Try again during DSE data availability."); st.stop()
symbol = st.selectbox("Select DSE symbol", symbols)
row = prices[prices.symbol.eq(symbol)].tail(1)
if not row.empty:
    r=row.iloc[0]; st.metric(symbol, f"{r.get('ltp', float('nan')):,.2f}" if r.get('ltp')==r.get('ltp') else "Unavailable", r.get('change', None))
history, h_err = get_history(symbol)
if h_err: st.warning(h_err)
if history.empty: st.info("Historical data is not available for this symbol.")
else:
    data=add_indicators(history)
    fig=go.Figure(); fig.add_trace(go.Candlestick(x=data.date, open=data.get("open"), high=data.get("high"), low=data.get("low"), close=data.close, name=symbol) if all(c in data for c in ["open","high","low"]) else go.Scatter(x=data.date,y=data.close,name="Close"))
    fig.add_trace(go.Scatter(x=data.date,y=data.sma_20,name="SMA 20")); fig.add_trace(go.Scatter(x=data.date,y=data.sma_50,name="SMA 50")); st.plotly_chart(fig,use_container_width=True)
    latest=data.iloc[-1]; a,b,c=st.columns(3); a.metric("RSI (14)", f"{latest.rsi:.2f}" if latest.rsi==latest.rsi else "N/A"); b.metric("MACD", f"{latest.macd:.3f}" if latest.macd==latest.macd else "N/A"); c.metric("History rows",len(data))
    st.dataframe(data.tail(30),use_container_width=True,hide_index=True)
