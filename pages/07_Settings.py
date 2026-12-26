import streamlit as st
from common import bd_functions, secret
st.title("⚙️ Settings & Diagnostics")
fns,err=bd_functions()
a,b,c=st.columns(3); a.metric("BDShare", "Ready" if not err else "Unavailable"); b.metric("Groq key", "Present" if secret("GROQ_API_KEY") else "Missing"); c.metric("AI password", "Present" if secret("AI_ASSISTANT_PASSWORD") else "Missing")
if err: st.error(f"BDShare import error: {err}")
else: st.success(f"BDShare functions loaded: {len(fns)}")
st.subheader("Required Streamlit Secrets")
st.code('GROQ_API_KEY = "your_groq_api_key"\nAI_ASSISTANT_PASSWORD = "your_private_password"',language="toml")
st.info("Add these under Streamlit Cloud → App settings → Secrets. Never commit secrets to GitHub.")
st.subheader("System dependencies")
st.code("streamlit\npandas\nnumpy\nta\nplotly\nbdshare\ngroq",language="text")
