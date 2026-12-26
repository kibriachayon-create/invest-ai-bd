import hmac, json
import streamlit as st
from common import get_market_snapshot, secret
st.title("🤖 Private INVEST-AI Assistant")
st.caption("Groq · GPT-OSS 120B · Private, read-only research assistant. It does not place trades.")
key=secret("GROQ_API_KEY"); password=secret("AI_ASSISTANT_PASSWORD")
if not key or not password:
    st.error("Missing GROQ_API_KEY or AI_ASSISTANT_PASSWORD in Streamlit Secrets.")
    st.code('GROQ_API_KEY = "your_groq_key"\nAI_ASSISTANT_PASSWORD = "your_private_password"',language="toml")
    st.stop()
if "private_ai_ok" not in st.session_state: st.session_state.private_ai_ok=False
if "private_ai_history" not in st.session_state: st.session_state.private_ai_history=[]
if not st.session_state.private_ai_ok:
    with st.form("ai_unlock"):
        entered=st.text_input("Private assistant password",type="password")
        unlock=st.form_submit_button("Unlock assistant")
    if unlock:
        if hmac.compare_digest(entered,password): st.session_state.private_ai_ok=True; st.rerun()
        else: st.error("Incorrect password")
    st.stop()
if st.button("Lock assistant"): st.session_state.private_ai_ok=False; st.session_state.private_ai_history=[]; st.rerun()
for m in st.session_state.private_ai_history:
    with st.chat_message(m["role"]): st.markdown(m["content"])
prompt=st.chat_input("Ask about DSE shares, indicators, risk or your research...")
if prompt:
    st.session_state.private_ai_history.append({"role":"user","content":prompt[:3000]})
    prices,status,_,err=get_market_snapshot()
    snapshot={"market_status":status,"feed_error":err,"retrieval_time_dhaka":__import__('datetime').datetime.now(__import__('zoneinfo').ZoneInfo('Asia/Dhaka')).isoformat(),"prices":prices.head(100).to_dict("records") if not prices.empty else []}
    system=("You are INVEST-AI BD's private Bangladesh DSE research assistant. Use only supplied snapshot for live facts; if absent say unavailable. Current-feed price timestamp is not independently verified; retrieval time is not trade time. Never invent prices, facts or news. Explain uncertainty, avoid certainty and do not issue personalized buy/sell instructions. Educational research only. Snapshot: "+json.dumps(snapshot,default=str))
    msgs=[{"role":"system","content":system}]+st.session_state.private_ai_history[-10:]
    try:
        from groq import Groq
        with st.chat_message("assistant"):
            with st.spinner("Researching..."):
                result=Groq(api_key=key).chat.completions.create(model="openai/gpt-oss-120b",messages=msgs,stream=False)
                answer=result.choices[0].message.content or "No response returned."
            st.markdown(answer)
        st.session_state.private_ai_history.append({"role":"assistant","content":answer})
    except Exception as exc: st.error(f"Groq request failed: {type(exc).__name__}: {exc}")
