
import streamlit as st
import pandas as pd
import plotly.express as px

st.set_page_config(
    page_title="INVEST-AI BD",
    page_icon="📈",
    layout="wide"
)

st.title("📈 INVEST-AI BD")
st.caption("AI-powered Bangladesh Investment Research")

st.warning("Phase 1 demo: These are illustrative figures, not live DSE data.")

# Demo data
data = pd.DataFrame({
    "Stock": ["BATBC", "GP", "BRACBANK",
              "SQURPHARMA", "CONTININS", "ALLTEX"],
    "Price": [348.5, 267, 53, 214, 42.8, 18.7],
    "Sector": ["Consumer", "Telecom", "Bank",
               "Pharma", "Insurance", "Textile"],
    "Change": [1.2, 0.8, 1.7, 0.9, 1.9, 1.1]
})

st.subheader("Market Overview")

c1, c2, c3 = st.columns(3)

c1.metric("DSEX", "Demo")
c2.metric("Turnover", "Pending")
c3.metric("Market Breadth", "Pending")

st.divider()

st.subheader("Stock Research")

stock = st.selectbox(
    "Select company",
    data["Stock"].tolist()
)

selected = data[data["Stock"] == stock]

st.metric("Illustrative price", selected["Price"].iloc[0])

st.write("Sector:", selected["Sector"].iloc[0])

st.subheader("Stock Watchlist")

st.dataframe(data, use_container_width=True)

st.subheader("Sector Analysis")

fig = px.bar(
    data,
    x="Sector",
    y="Change",
    title="Illustrative sector performance"
)

st.plotly_chart(fig, use_container_width=True)

st.subheader("AI Research Assistant")

question = st.text_input(
    "Ask your investment research question"
)

if st.button("Submit Research Question"):
    if question:
        st.info(
            "AI research integration will be added in Phase 4. "
            "No investment conclusion has been generated."
        )

st.divider()

st.caption(
    "INVEST-AI BD | Phase 1 | Research prototype"
)
