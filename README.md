# INVEST-AI BD v4 — Multi-page DSE Research Terminal

This project adds a native Streamlit multi-page navigation shell around the user's existing v3.3.1 dashboard. The original dashboard is preserved in `pages/01_Dashboard.py`, including its BDShare feeds, historical diagnostics, 50-stock ranking engine, individual analysis, risk calculator and private Groq assistant.

## Pages
- Dashboard & Technical Ranking — preserved existing v3.3.1 app.
- Live Market — BDShare live/backup feed, market table and CSV export.
- Stock Explorer — historical price chart, SMA, EMA, RSI and MACD.
- Watchlist & Alerts — session-based watchlist and price thresholds.
- Portfolio Tracker — session-based holdings and unrealized P/L estimate.
- Private AI Assistant — separate private Groq GPT-OSS 120B chat using current feed snapshot.
- Settings & Diagnostics — BDShare/Groq configuration status.
- Fundamentals & News — BDShare P/E data, company details and news feed.
- Advanced Screener — filter live feed by price, volume and percentage change.

## Deploy
1. Replace the repository contents with this folder's contents (or copy files preserving paths).
2. Keep the existing Streamlit Cloud app's main file as `app.py`.
3. Add requirements from `requirements.txt`.
4. In Streamlit Cloud → App settings → Secrets, preserve/add:

```toml
GROQ_API_KEY = "your_groq_api_key"
AI_ASSISTANT_PASSWORD = "your_private_password"
```

5. Commit and push. Test Dashboard first, then each new page.

## Important implementation notes
- The Dashboard is preserved as the existing v3.3.1 source, rather than rewritten.
- New pages use shared `common.py` helpers and BDShare's existing function family.
- Watchlist, alerts and portfolio are session-only in this version; they reset when the session ends. Persistent storage is a later phase.
- Stock prices can be delayed or incomplete. Retrieval time is not an independently verified trade timestamp. Fallback prices are labelled and should not be treated as verified live prices.
- No trade execution or guaranteed predictions are provided.
