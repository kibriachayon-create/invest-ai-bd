import streamlit as st
from navigation import render_page_header
import pandas as pd
from datetime import datetime

import db
from bdshare import get_historical_data

db.init_db()

st.set_page_config(page_title="AI Accuracy Checker", layout="wide")

render_page_header()
st.title("🎯 AI Accuracy Checker")
st.caption(
    "Compares saved model predictions (stored in Supabase) against actual DSE price movement "
    "after the prediction date. Use this to see which model predicts best."
)


@st.cache_data(ttl=600, show_spinner=False)
def fetch_history(symbol, start_str, end_str):
    try:
        raw = get_historical_data(start_str, end_str, symbol)
        if not isinstance(raw, pd.DataFrame) or raw.empty:
            return pd.DataFrame()
        df = raw.copy()
        if isinstance(df.index, pd.DatetimeIndex) or str(df.index.name).lower() in ("date", "datetime"):
            df = df.reset_index()
        df.columns = [str(c).strip().lower().replace(" ", "_") for c in df.columns]
        date_col = next((c for c in df.columns if "date" in c), None)
        close_col = next((c for c in df.columns if c in ("close", "ltp", "last_trade_price", "price")), None)
        if not date_col or not close_col:
            return pd.DataFrame()
        out = df[[date_col, close_col]].rename(columns={date_col: "date", close_col: "close"})
        out["date"] = pd.to_datetime(out["date"], errors="coerce")
        out["close"] = pd.to_numeric(out["close"], errors="coerce")
        out = out.dropna().sort_values("date").reset_index(drop=True)
        return out
    except Exception:
        return pd.DataFrame()


saved = db.list_ai_predictions()
if not saved:
    st.info(
        "No saved predictions found yet.\n\n"
        "Go to **08 · Multi-model AI stock research comparison**, run the comparison, "
        "then click **💾 Save all model picks to Supabase**. Come back here afterwards."
    )
    st.stop()

df = pd.DataFrame(saved)
if "pred_date" not in df.columns or "symbol" not in df.columns:
    st.warning("Saved predictions table is missing required columns.")
    st.dataframe(df)
    st.stop()

df["pred_date"] = pd.to_datetime(df["pred_date"], errors="coerce").dt.date
df = df.dropna(subset=["pred_date", "symbol"])
df["symbol"] = df["symbol"].astype(str).str.upper().str.strip()

horizons = st.multiselect(
    "Evaluation horizon (trading days after prediction)",
    options=[5, 10, 20, 30, 60],
    default=[5, 10, 20],
)

if not horizons:
    st.warning("Select at least one horizon.")
    st.stop()

today = datetime.today().date()
min_pred = df["pred_date"].min()
start_fetch = (pd.Timestamp(min_pred) - pd.Timedelta(days=10)).date().isoformat()
end_fetch = today.isoformat()

results = []
pending = []
symbols = sorted(df["symbol"].unique())

progress = st.progress(0.0)
status = st.empty()

for idx, sym in enumerate(symbols):
    status.write(f"Fetching history for {sym} ({idx + 1}/{len(symbols)})...")
    hist = fetch_history(sym, start_fetch, end_fetch)
    if hist.empty:
        progress.progress((idx + 1) / max(len(symbols), 1))
        continue

    sub = df[df["symbol"] == sym]
    for _, row in sub.iterrows():
        pdate = pd.Timestamp(row["pred_date"])
        after = hist[hist["date"] >= pdate]
        if after.empty:
            continue
        entry_price = float(after["close"].iloc[0])
        if entry_price <= 0:
            continue
        entry_date = after["date"].iloc[0]

        for h in horizons:
            # h trading days after entry
            if len(after) > h:
                exit_price = float(after["close"].iloc[h])
                exit_date = after["date"].iloc[h]
            else:
                pending.append({
                    "Model": row.get("model", ""), "Symbol": sym,
                    "Pred Date": row["pred_date"], "Horizon (sessions)": h,
                    "Available sessions": max(len(after) - 1, 0),
                    "Latest available date": after["date"].iloc[-1].date(),
                    "Status": "Pending - horizon not completed",
                })
                continue
            ret_pct = (exit_price / entry_price - 1) * 100
            results.append({
                "Model": row.get("model", ""),
                "Rank": row.get("rank", None),
                "Symbol": sym,
                "Pred Date": row["pred_date"],
                "Entry Date": entry_date.date() if hasattr(entry_date, "date") else entry_date,
                "Entry Price": round(entry_price, 2),
                "Horizon (days)": h,
                "Exit Date": exit_date.date() if hasattr(exit_date, "date") else exit_date,
                "Exit Price": round(exit_price, 2),
                "Return %": round(ret_pct, 2),
                "Win": "Yes" if ret_pct > 0 else "No",
                "Remark": str(row.get("remark", ""))[:200],
            })
    progress.progress((idx + 1) / max(len(symbols), 1))

status.empty()
progress.empty()

if pending:
    st.subheader("Pending evaluations")
    st.caption("Predictions are not counted as wins or losses until the full trading-session horizon has elapsed.")
    st.dataframe(pd.DataFrame(pending), use_container_width=True, hide_index=True)

if not results:
    st.warning("No prediction has completed the selected evaluation horizons yet. Pending predictions are excluded from the leaderboard.")
    st.stop()

res_df = pd.DataFrame(results)

st.subheader("Detail table")
st.dataframe(res_df, use_container_width=True, hide_index=True)

st.subheader("Model Leaderboard")
st.caption("Average return % across all evaluated picks. Higher is better.")

for h in horizons:
    sub = res_df[res_df["Horizon (days)"] == h]
    if sub.empty:
        continue
    st.markdown(f"#### Horizon: {h} trading days")
    leader = (
        sub.groupby("Model")
        .agg(
            Picks=("Symbol", "count"),
            Avg_Return=("Return %", "mean"),
            Win_Rate=("Win", lambda s: (s == "Yes").mean() * 100),
        )
        .reset_index()
        .sort_values("Avg_Return", ascending=False)
    )
    leader["Avg_Return"] = leader["Avg_Return"].round(2)
    leader["Win_Rate"] = leader["Win_Rate"].round(1)
    st.dataframe(leader, use_container_width=True, hide_index=True)

st.download_button(
    "⬇️ Download evaluation CSV",
    res_df.to_csv(index=False).encode("utf-8-sig"),
    file_name=f"ai_accuracy_eval_{today.isoformat()}.csv",
    mime="text/csv",
)
