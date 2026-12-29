"""Portfolio review with transparent AI-assisted hold/review/sell analysis."""
import os,json
import pandas as pd
import streamlit as st
import db
from common import bd_functions,norm_prices,get_history
from risk import check_risk_rules
from ui_theme import render_shell

st.set_page_config(page_title="Portfolio Manager | INVEST-AI BD",page_icon="💼",layout="wide")
db.init_db()
render_shell("Portfolio Manager")
st.title("💼 Portfolio Manager")
st.caption("Your transactions, live valuation, exposure, risk checks and evidence-led AI position review.")
def secret(n,d=""):
    try:return st.secrets.get(n,d) or d
    except Exception:return os.getenv(n,d)
fns,err=bd_functions()
@st.cache_data(ttl=120,show_spinner=False)
def load_prices():
    if err:return {}
    frames=[]
    for name in ("get_current_trade_data","get_last_trade_price_data"):
        try:
            raw=fns[name]()
            df=norm_prices(raw)
            if not df.empty: frames.append(df[["symbol","ltp"]])
        except Exception: pass
    if not frames:return {}
    x=pd.concat(frames).dropna(subset=["ltp"]).drop_duplicates("symbol",keep="first")
    return dict(zip(x.symbol.astype(str).str.upper(),pd.to_numeric(x.ltp,errors="coerce")))
prices=load_prices()
st.caption("Database: PostgreSQL" if db.IS_POSTGRES else "Database: local SQLite (Streamlit-hosted local files may not persist through rebuilds; configure DATABASE_URL for durable storage).")
st.subheader("Record a trade")
available=sorted(prices)
with st.form("portfolio_trade_form"):
    c1,c2,c3=st.columns(3)
    symbol=c1.selectbox("Symbol",available) if available else c1.text_input("Symbol").upper()
    side=c2.selectbox("Side",["BUY","SELL"])
    qty=c3.number_input("Quantity",min_value=1,value=100,step=1)
    c4,c5,c6=st.columns(3)
    price=c4.number_input("Price (BDT)",min_value=0.0,value=float(prices.get(symbol,0) or 0),step=.1)
    fees=c5.number_input("Fees",min_value=0.0,value=0.0,step=1.0)
    trade_date=c6.date_input("Trade date")
    note=st.text_input("Note")
    save=st.form_submit_button("Save transaction",type="primary",use_container_width=True)
if save:
    if not symbol or price<=0:st.error("Enter a valid symbol and execution price.")
    else:
        db.add_transaction(symbol,side,trade_date.isoformat(),price,qty,fees,note);st.success("Transaction saved.");st.rerun()
summary=db.portfolio_summary(prices)
if summary["rows"]:
    k=st.columns(4)
    k[0].metric("Market value",f"৳{summary['total_market_value']:,.0f}")
    k[1].metric("Invested cost",f"৳{summary['total_cost']:,.0f}")
    k[2].metric("Unrealized P/L",f"৳{summary['total_unrealized_pl']:,.0f}" if summary["total_unrealized_pl"] is not None else "—")
    k[3].metric("Realized P/L",f"৳{summary['total_realized_pl']:,.0f}")
    holdings=pd.DataFrame(summary["rows"])
    st.subheader("Current holdings")
    st.dataframe(holdings,use_container_width=True,hide_index=True)
    st.download_button("Export holdings CSV",holdings.to_csv(index=False).encode("utf-8-sig"),"invest_ai_portfolio.csv","text/csv")
    st.subheader("AI position review")
    api=secret("GROQ_API_KEY");model=secret("GROQ_MODEL","llama-3.3-70b-versatile")
    if not api:
        st.warning("Add GROQ_API_KEY in Streamlit Secrets to enable AI reviews.")
    if st.button("Analyse my portfolio",type="primary",use_container_width=True,disabled=not api):
        evidence=[]
        for row in summary["rows"]:
            sym=str(row.get("symbol","")).upper()
            hist,herr=get_history(sym,365)
            tech={}
            if hist is not None and not hist.empty and "close" in hist:
                close=pd.to_numeric(hist.close,errors="coerce").dropna()
                if len(close)>=20:
                    delta=close.diff(); gain=delta.clip(lower=0).rolling(14).mean(); loss=-delta.clip(upper=0).rolling(14).mean()
                    rs=gain/loss.replace(0,float("nan"))
                    tech={"history_date":str(hist.date.iloc[-1]),"sessions":len(close),"return_20d_pct":round(float((close.iloc[-1]/close.iloc[-21]-1)*100),2),"sma20":round(float(close.rolling(20).mean().iloc[-1]),2),"rsi14":round(float((100-100/(1+rs.iloc[-1]))),2) if pd.notna(rs.iloc[-1]) else None}
            evidence.append({"position":row,"technical_evidence":tech,"history_note":herr if not tech else None})
        payload={"portfolio_summary":{k:v for k,v in summary.items() if k!="rows"},"positions":evidence}
        prompt="""Review each position separately. For every holding return: ACTION (HOLD / REVIEW / REDUCE / EXIT CANDIDATE), confidence (LOW/MEDIUM/HIGH), evidence, key risks, what would invalidate the view, and next data to verify. Distinguish unrealized loss from investment thesis failure. Do not recommend a sale solely because a position is down. Never invent fundamentals or news. If evidence is insufficient choose REVIEW, not an unjustified HOLD/SELL. Give a portfolio concentration/risk summary. This is decision support, not an order instruction.\n\nEVIDENCE:\n"""+json.dumps(payload,default=str)
        try:
            from groq import Groq
            with st.spinner("Reviewing holdings and technical evidence…"):
                res=Groq(api_key=api,timeout=90).chat.completions.create(model=model,messages=[{"role":"system","content":"You are a conservative Bangladesh DSE portfolio risk analyst. Be evidence-bound and explicit about missing data."},{"role":"user","content":prompt}],temperature=.15,max_tokens=2400)
            st.session_state["portfolio_ai_review"]=res.choices[0].message.content or "No analysis returned."
        except Exception as e:st.error(f"AI review failed: {type(e).__name__}: {e}")
    if st.session_state.get("portfolio_ai_review"):
        st.markdown(st.session_state["portfolio_ai_review"])
    warnings=check_risk_rules(summary)
    st.subheader("Risk checks")
    for w in warnings: st.warning(w.get("message","Risk alert"))
    if not warnings:st.success("No configured portfolio risk rule was triggered.")
else:st.info("No holdings yet. Record your BUY transactions above to build the portfolio.")
with st.expander("Transaction history"):
    tx=db.list_transactions()
    if tx:
        df=pd.DataFrame(tx);st.dataframe(df,use_container_width=True,hide_index=True)
        txid=st.number_input("Transaction ID to delete",min_value=0,step=1)
        if st.button("Delete selected transaction"):
            db.delete_transaction(int(txid));st.rerun()
    else:st.info("No transactions recorded.")
st.caption("AI reviews use the portfolio records and available daily price history supplied above. Company disclosures, corporate actions, tax, fees and real-time execution conditions may be missing. Verify before acting.")
