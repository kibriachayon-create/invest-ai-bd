"""INVEST-AI BD Market Intelligence: chart studio, market breadth, comparison and screener."""
from __future__ import annotations
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st
from navigation import render_page_header
from common import add_indicators, bd_functions, get_history, get_market_snapshot
from ai_explanations import explain_chart

st.set_page_config(page_title="Market Intelligence | INVEST-AI BD",page_icon="📊",layout="wide")

render_page_header()
st.title("📊 Market Intelligence")
st.caption("Chart-first DSE research workspace · market breadth · technical chart studio · multi-stock comparison · screener")

prices,market_status,market_info,feed_error=get_market_snapshot()
if feed_error: st.error(f"Market data provider: {feed_error}")
if prices is None or prices.empty:
    st.warning("No market price feed is available. Try again when BDShare recovers.")
    st.stop()
prices=prices.copy()
if "price_source" in prices.columns:
    prices=prices[prices["price_source"].astype(str).str.lower().eq("current trade feed")].copy()
if prices.empty:
    st.warning("Only fallback/unverified prices are available. Market breadth, live rankings and price-based recommendations are disabled until the current trade feed returns.")
    st.stop()
prices["symbol"]=prices["symbol"].astype(str).str.upper().str.strip()
prices["ltp"]=pd.to_numeric(prices.get("ltp"),errors="coerce")
prices=prices[prices["symbol"].ne("")].drop_duplicates("symbol",keep="last")
priced=prices[prices["ltp"].gt(0)].copy()
if priced.empty:
    st.warning("The provider returned no valid positive prices.")
    st.stop()

def num_col(frame,name):
    return pd.to_numeric(frame[name],errors="coerce") if name in frame else pd.Series(np.nan,index=frame.index)

def fmt(value,dec=2):
    return "—" if pd.isna(value) else f"{value:,.{dec}f}"

# Derive percent change only from an identifiable previous close. Provider 'change'
# is treated as an absolute amount, never assumed to be a percentage.
priced["ycp"]=num_col(priced,"ycp")
priced["change_pct"]=np.where(priced["ycp"].gt(0),(priced["ltp"]/priced["ycp"]-1)*100,np.nan)
priced["volume"]=num_col(priced,"volume")
priced["value_provider_unit"]=num_col(priced,"value")
symbols=sorted(priced["symbol"].unique().tolist())
fns,fn_error=bd_functions()
universe=symbols
universe_source="Current trade feed"
if not fn_error and fns.get("get_current_trading_code"):
    try:
        raw=fns["get_current_trading_code"]()
        if isinstance(raw,(list,tuple)) and raw and all(not isinstance(x,(dict,list,tuple)) for x in raw):
            codes=sorted({str(x).strip().upper() for x in raw if str(x).strip() and str(x).lower()!="nan"})
        else:
            code_df=raw.copy() if isinstance(raw,pd.DataFrame) else pd.DataFrame(raw)
            code_df.columns=[str(c).strip().lower().replace(" ","_") for c in code_df.columns]
            sc=next((c for c in code_df.columns if c in ("symbol","trading_code","code","tradingcode")),None)
            if sc is None and len(code_df.columns)==1: sc=code_df.columns[0]
            codes=sorted({str(x).strip().upper() for x in code_df[sc].dropna() if str(x).strip() and str(x).lower()!="nan"}) if sc else []
        if codes:
            universe=codes
            universe_source="BDShare trading-code list (not independently classified)"
    except Exception:
        pass

with st.expander("Chart and market controls", expanded=False):
    st.subheader("Market workspace")
    st.caption(f"Provider status: {market_status}")
    st.caption(f"Current priced symbols: {len(priced):,}")
    st.caption(f"Screening universe: {len(universe):,} · {universe_source}")
    if st.button("↻ Refresh provider data",use_container_width=True):
        st.cache_data.clear(); st.rerun()
    st.divider()
    selected=st.selectbox("Primary symbol",symbols,index=0)
    days=st.select_slider("Chart history (calendar days)",options=[90,180,365,550,730,1100],value=550)
    chart_type=st.radio("Chart style",["Candlestick","Close line"],horizontal=True)
    show_sma=st.checkbox("SMA 20 / 50",True)
    show_ema=st.checkbox("EMA 20 / 50",False)
    show_bollinger=st.checkbox("Bollinger Bands",False)
    show_volume=st.checkbox("Volume",True)
    show_rsi=st.checkbox("RSI panel",True)
    show_macd=st.checkbox("MACD panel",True)
    show_stoch=st.checkbox("Stochastic panel",False)

adv=priced[priced["change_pct"].gt(0)].sort_values("change_pct",ascending=False)
dec=priced[priced["change_pct"].lt(0)].sort_values("change_pct")
unch=priced[priced["change_pct"].eq(0)]
total_value=priced["value_provider_unit"].sum(min_count=1)
k=st.columns(5)
k[0].metric("Priced instruments",f"{len(priced):,}")
k[1].metric("Advancers",f"{len(adv):,}")
k[2].metric("Decliners",f"{len(dec):,}")
k[3].metric("Unchanged",f"{len(unch):,}")
k[4].metric("Reported value",fmt(total_value,0),help="Provider-native unit. Not converted to BDT until the feed unit is verified.")

tab_overview,tab_chart,tab_compare,tab_screen,tab_market=st.tabs(["🌐 Market overview","📈 Chart studio","⚖️ Compare stocks","🔎 Screener","📋 Market data"])

with tab_overview:
    st.subheader("Market breadth")
    if len(adv)+len(dec)+len(unch):
        breadth=go.Figure(go.Pie(labels=["Advancers","Decliners","Unchanged"],values=[len(adv),len(dec),len(unch)],hole=.62))
        breadth.update_layout(height=280,template="plotly_dark",margin=dict(l=5,r=5,t=15,b=5),showlegend=True)
        st.plotly_chart(breadth,use_container_width=True)
    a,b=st.columns(2)
    with a:
        st.markdown("**Top gainers (verified YCP required)**")
        st.dataframe(adv[[c for c in ["symbol","ltp","change_pct","volume"] if c in adv]].head(15).rename(columns={"symbol":"Symbol","ltp":"LTP ৳","change_pct":"Change %","volume":"Volume"}),use_container_width=True,hide_index=True)
    with b:
        st.markdown("**Top decliners (verified YCP required)**")
        st.dataframe(dec[[c for c in ["symbol","ltp","change_pct","volume"] if c in dec]].head(15).rename(columns={"symbol":"Symbol","ltp":"LTP ৳","change_pct":"Change %","volume":"Volume"}),use_container_width=True,hide_index=True)
    st.markdown("**Most active by provider-reported traded value**")
    active=priced.sort_values("value_provider_unit",ascending=False,na_position="last")
    st.dataframe(active[[c for c in ["symbol","ltp","change_pct","volume","value_provider_unit","trade"] if c in active]].head(20).rename(columns={"symbol":"Symbol","ltp":"LTP ৳","change_pct":"Change %","volume":"Volume","value_provider_unit":"Value (provider unit)","trade":"Trades"}),use_container_width=True,hide_index=True)
    st.caption("No percent change is inferred from an ambiguous provider field. Feed retrieval time is not the exchange's last-trade timestamp.")

@st.cache_data(ttl=600,show_spinner=False)
def load_chart_history(symbol,period):
    return get_history(symbol,int(period))

def history_with_indicators(symbol,period):
    h,err=load_chart_history(symbol,period)
    return (add_indicators(h) if h is not None and not h.empty else pd.DataFrame()),err

with tab_chart:
    st.subheader(f"{selected} · Interactive technical chart")
    with st.spinner("Loading daily price history…"):
        hist,herr=history_with_indicators(selected,days)
    if herr: st.warning(herr)
    if hist.empty:
        st.info("No historical data is available for this instrument.")
    else:
        last=hist.iloc[-1]
        m=st.columns(5)
        m[0].metric("Latest close",f"৳{fmt(last.get('close'))}")
        m[1].metric("RSI 14",fmt(last.get("rsi")))
        m[2].metric("MACD histogram",fmt(last.get("macd_hist")))
        m[3].metric("Volume ratio",fmt(last.get("volume_ratio"),2)+"x" if pd.notna(last.get("volume_ratio")) else "—")
        m[4].metric("20-session return",f"{last.get('return_20'):+.2f}%" if pd.notna(last.get("return_20")) else "—")
        rows=1+int(show_volume)+int(show_rsi)+int(show_macd)+int(show_stoch)
        heights=[0.52]+([0.14] if show_volume else [])+([0.14] if show_rsi else [])+([0.14] if show_macd else [])+([0.14] if show_stoch else [])
        fig=make_subplots(rows=rows,cols=1,shared_xaxes=True,vertical_spacing=.025,row_heights=heights)
        if chart_type=="Candlestick" and {"open","high","low","close"}.issubset(hist.columns):
            fig.add_trace(go.Candlestick(x=hist.date,open=hist.open,high=hist.high,low=hist.low,close=hist.close,name="OHLC"),row=1,col=1)
        else:
            fig.add_trace(go.Scatter(x=hist.date,y=hist.close,name="Close",mode="lines"),row=1,col=1)
        if show_sma:
            for col,label in [("sma_20","SMA 20"),("sma_50","SMA 50")]:
                fig.add_trace(go.Scatter(x=hist.date,y=hist[col],name=label,mode="lines"),row=1,col=1)
        if show_ema:
            for col,label in [("ema_20","EMA 20"),("ema_50","EMA 50")]:
                fig.add_trace(go.Scatter(x=hist.date,y=hist[col],name=label,mode="lines"),row=1,col=1)
        if show_bollinger:
            fig.add_trace(go.Scatter(x=hist.date,y=hist.bb_upper,name="BB upper",line=dict(dash="dot")),row=1,col=1)
            fig.add_trace(go.Scatter(x=hist.date,y=hist.bb_lower,name="BB lower",line=dict(dash="dot")),row=1,col=1)
        chart_indicators={k:(float(last[k]) if pd.notna(last.get(k)) else None) for k in ["close","rsi","macd","macd_signal","macd_hist","sma_20","sma_50","ema_20","ema_50","atr_14","stoch_k","stoch_d","volume_ratio","return_5","return_20"]}
        chart_ai_key=f"mi_chart_explanation_{selected}"
        if st.button("Explain this chart with AI",key="mi_ai_chart",use_container_width=True):
            with st.spinner("Interpreting the displayed indicators…"):
                st.session_state[chart_ai_key]=explain_chart(selected,chart_indicators,last.get("date"))
        chart_ai=st.session_state.get(chart_ai_key)
        if chart_ai:
            st.markdown("**Chart interpretation**")
            st.caption(f"Source: {chart_ai.get('provider')}")
            st.write(chart_ai.get("text"))
            if chart_ai.get("warning"): st.info(chart_ai["warning"])
        r=2
        if show_volume and "volume" in hist:
            fig.add_trace(go.Bar(x=hist.date,y=hist.volume,name="Volume"),row=r,col=1); r+=1
        if show_rsi:
            fig.add_trace(go.Scatter(x=hist.date,y=hist.rsi,name="RSI 14"),row=r,col=1)
            fig.add_hline(y=70,line_dash="dot",row=r,col=1); fig.add_hline(y=30,line_dash="dot",row=r,col=1); r+=1
        if show_macd:
            fig.add_trace(go.Scatter(x=hist.date,y=hist.macd,name="MACD"),row=r,col=1)
            fig.add_trace(go.Scatter(x=hist.date,y=hist.macd_signal,name="Signal"),row=r,col=1)
            fig.add_trace(go.Bar(x=hist.date,y=hist.macd_hist,name="Histogram"),row=r,col=1); r+=1
        if show_stoch:
            fig.add_trace(go.Scatter(x=hist.date,y=hist.stoch_k,name="%K"),row=r,col=1)
            fig.add_trace(go.Scatter(x=hist.date,y=hist.stoch_d,name="%D"),row=r,col=1)
            fig.add_hline(y=80,line_dash="dot",row=r,col=1); fig.add_hline(y=20,line_dash="dot",row=r,col=1)
        fig.update_layout(height=max(560,260+150*(rows-1)),template="plotly_dark",xaxis_rangeslider_visible=False,
                          margin=dict(l=8,r=8,t=25,b=8),legend=dict(orientation="h",y=1.02),
                          hovermode="x unified",dragmode="pan")
        config={"displaylogo":False,"scrollZoom":True,"modeBarButtonsToAdd":["drawline","drawopenpath","drawrect","eraseshape"]}
        st.plotly_chart(fig,use_container_width=True,config=config)
        st.caption(f"{len(hist):,} daily observations · latest history date {pd.to_datetime(hist.date.iloc[-1]).date()} · drawing tools are chart annotations, not exchange order tools.")
        detail_cols=["date","open","high","low","close","volume","rsi","macd","macd_signal","sma_20","sma_50","atr_14","stoch_k"]
        with st.expander("Historical data and indicator values"):
            st.dataframe(hist[[x for x in detail_cols if x in hist]].tail(150).sort_values("date",ascending=False),use_container_width=True,hide_index=True)
            st.download_button("Download chart history CSV",hist.to_csv(index=False).encode("utf-8-sig"),f"{selected}_history.csv","text/csv")

with tab_compare:
    st.subheader("Compare up to five DSE stocks")
    selected_compare=st.multiselect("Symbols",symbols,default=[selected],max_selections=5)
    compare_period=st.selectbox("Comparison period (calendar days)",[90,180,365,550,730],index=3)
    if st.button("Build comparison chart",type="primary") and selected_compare:
        fig=go.Figure(); summary=[]
        for sym in selected_compare:
            h,e=load_chart_history(sym,compare_period)
            if h is None or h.empty:
                summary.append({"Symbol":sym,"Status":e or "No history"}); continue
            h=h.sort_values("date").copy()
            h["normalized"]=pd.to_numeric(h.close,errors="coerce")/pd.to_numeric(h.close,errors="coerce").dropna().iloc[0]*100
            fig.add_trace(go.Scatter(x=h.date,y=h.normalized,name=sym,mode="lines"))
            summary.append({"Symbol":sym,"Status":"OK","Latest close":h.close.iloc[-1],"Period return %":(h.close.iloc[-1]/h.close.iloc[0]-1)*100,"Observations":len(h)})
        fig.update_layout(height=460,template="plotly_dark",yaxis_title="Indexed price (first close = 100)",hovermode="x unified")
        st.plotly_chart(fig,use_container_width=True)
        st.dataframe(pd.DataFrame(summary),use_container_width=True,hide_index=True)

with tab_screen:
    st.subheader("Technical stock screener")
    st.caption("This scans the discovered provider trading-code universe where available. It records failed and insufficient-history symbols rather than silently dropping them.")
    c1,c2,c3=st.columns(3)
    min_rows=c1.slider("Minimum observations",20,150,55,5)
    filter_name=c2.selectbox("Signal",["All","Above SMA 20","Above SMA 20 and 50","MACD bullish","RSI below 35","RSI 45–65","Volume surge ≥1.5x"])
    max_symbols=c3.selectbox("Scan size",[25,50,100,200,"All discovered"],index=2)
    if st.button("Run technical screener",type="primary",use_container_width=True):
        scan_symbols=universe if max_symbols=="All discovered" else universe[:int(max_symbols)]
        rows=[]; failed=[]; prog=st.progress(0); status=st.empty()
        for i,sym in enumerate(scan_symbols):
            status.write(f"Scanning {sym} · {i+1:,}/{len(scan_symbols):,}")
            h,e=get_history(sym,550)
            if h is None or h.empty:
                failed.append({"Symbol":sym,"Reason":e or "No history"})
            else:
                x=add_indicators(h); z=x.iloc[-1]
                if len(x)<min_rows:
                    failed.append({"Symbol":sym,"Reason":f"Only {len(x)} observations"})
                else:
                    rows.append({"Symbol":sym,"Close":z.get("close"),"RSI":z.get("rsi"),"MACD":z.get("macd"),"MACD signal":z.get("macd_signal"),
                                 "SMA 20":z.get("sma_20"),"SMA 50":z.get("sma_50"),"Volume ratio":z.get("volume_ratio"),
                                 "Return 5d %":z.get("return_5"),"Return 20d %":z.get("return_20"),"History date":z.get("date")})
            prog.progress((i+1)/max(len(scan_symbols),1))
        prog.empty(); status.empty()
        out=pd.DataFrame(rows)
        if not out.empty:
            if filter_name=="Above SMA 20": out=out[out.Close>out["SMA 20"]]
            elif filter_name=="Above SMA 20 and 50": out=out[(out.Close>out["SMA 20"])&(out.Close>out["SMA 50"])]
            elif filter_name=="MACD bullish": out=out[out.MACD>out["MACD signal"]]
            elif filter_name=="RSI below 35": out=out[out.RSI<35]
            elif filter_name=="RSI 45–65": out=out[out.RSI.between(45,65)]
            elif filter_name=="Volume surge ≥1.5x": out=out[out["Volume ratio"]>=1.5]
            out=out.sort_values(["Return 20d %","Volume ratio"],ascending=[False,False],na_position="last")
        st.session_state["mi_technical_results"]=out
        st.session_state["mi_technical_failures"]=pd.DataFrame(failed)
    out=st.session_state.get("mi_technical_results",pd.DataFrame())
    if not out.empty:
        st.dataframe(out,use_container_width=True,hide_index=True)
        st.download_button("Download screener CSV",out.to_csv(index=False).encode("utf-8-sig"),"invest_ai_technical_screener.csv","text/csv")
    elif "mi_technical_results" in st.session_state: st.info("No stocks matched the selected filter.")
    failed=st.session_state.get("mi_technical_failures",pd.DataFrame())
    if not failed.empty:
        with st.expander(f"Failed / excluded symbols ({len(failed)})"): st.dataframe(failed,use_container_width=True,hide_index=True)

with tab_market:
    st.subheader("Available current-market data")
    search=st.text_input("Search trading code",placeholder="GP, BATBC, SQURPHARMA…")
    view=priced.copy()
    if search.strip(): view=view[view.symbol.str.contains(search.strip().upper(),regex=False)]
    cols=[c for c in ["symbol","ltp","ycp","change_pct","high","low","volume","value_provider_unit","trade","price_source"] if c in view]
    st.dataframe(view[cols].sort_values("symbol").rename(columns={"symbol":"Symbol","ltp":"LTP ৳","ycp":"Yesterday close","change_pct":"Change %","high":"High","low":"Low","volume":"Volume","value_provider_unit":"Value (provider unit)","trade":"Trades","price_source":"Price source"}),use_container_width=True,hide_index=True,height=650)
    st.download_button("Download current market CSV",view.to_csv(index=False).encode("utf-8-sig"),"invest_ai_market_snapshot.csv","text/csv")
st.divider()
st.caption("INVEST-AI BD · Research and decision support only. Price history is daily, not tick-by-tick. Verify disclosures, instrument eligibility, liquidity units and market status independently.")
