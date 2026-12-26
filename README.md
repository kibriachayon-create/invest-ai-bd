# INVEST-AI BD v4.1.2

## Deploy
1. Back up the current GitHub repository.
2. Extract this ZIP and copy `app.py` and `requirements.txt` into the repository root, replacing the old files.
3. Commit and push; Streamlit Cloud will redeploy.
4. Keep existing Streamlit Secrets; never put API keys in source code.

## Included
- Full eligible current-feed DSE universe technical ranking (not capped at 100); display limit affects only visible rows.
- Stock explorer with all scalar and tabular company details returned by BDShare, plus latest P/E data where available.
- On-demand DSE-wide ownership movement scan. It ranks only explicit provider-returned change fields for director, government, institutional and foreign holdings; public holding is displayed when present. Missing or single-period data is not converted into a change.
- Five-model AI comparison (ChatGPT/OpenAI, Claude/Anthropic, Grok/xAI, DeepSeek and Gemini) when corresponding keys are configured; sends the complete eligible DSE technical-ranking universe rather than only the top 60 rows. Model IDs are configurable in Streamlit Secrets.
- Private Groq AI assistant, dark/light appearance, responsive layout, CSV exports, diagnostics and session watchlist.

## Secrets
Required for private Groq assistant:
```toml
GROQ_API_KEY = "your-existing-groq-key"
AI_ASSISTANT_PASSWORD = "your-private-password"
```
Optional provider keys:
```toml
OPENAI_API_KEY = "..."
OPENAI_MODEL = "gpt-6.1-terra"
ANTHROPIC_API_KEY = "..."
ANTHROPIC_MODEL = "claude-sonnet-5-6"
XAI_API_KEY = "..."
XAI_MODEL = "grok-4.7"
DEEPSEEK_API_KEY = "..."
DEEPSEEK_MODEL = "deepseek-flash"
GEMINI_API_KEY = "..."
GEMINI_MODEL = "gemini-3.8-flash"
```
Optional model overrides: `OPENAI_MODEL`, `ANTHROPIC_MODEL`, `XAI_MODEL`, `DEEPSEEK_MODEL`, `GEMINI_MODEL`.

## Important data limitations
- Ownership movement ranking requires explicit comparable change fields in BDShare company-detail responses. If the source returns only a single-period ownership snapshot or no ownership data, the scanner reports that no valid ranking can be produced.
- Fundamental fields vary by company and by source availability; the explorer displays what BDShare actually returns and does not manufacture missing ratios.
- Full-universe historical analysis and ownership scanning can take several minutes and depend on BDShare availability/rate limits. Ownership scan is on-demand and cached company details may be reused.
- Fallback prices are excluded from technical ranking. BDShare current-feed retrieval time is not necessarily the exchange trade timestamp.
- Five-model comparison is opt-in; only configured providers are called after the user presses the button. It sends the complete eligible technical-ranking table, which may increase token usage and API charges. Model output is advisory and should be independently checked.
- Watchlist is session-only.

## Run locally
`pip install -r requirements.txt` then `streamlit run app.py`.

Educational research only. Historical indicators are backward-looking, not forecasts or buy/sell instructions.
## Portfolio assistant (v4.2)

New pages:
- `pages/5_Portfolio.py` — transaction ledger, holdings, unrealized/realized P/L,
  equity curve, risk rules, portfolio-aware AI prompt.
- `pages/6_Watchlist.py` — persistent watchlist (survives session).

New modules:
- `db.py` — SQLite storage (transactions, watchlist, snapshots).
- `risk.py` — concentration + stop-loss checks.
- `ai_context.py` — injects portfolio summary into AI prompts.

### Persistence note
SQLite file `invest_ai.db` is wiped on Streamlit Cloud redeploy.
For long-term storage, set `INVEST_DB_PATH` to a mounted volume or swap
`get_conn()` in `db.py` to Postgres (Supabase free tier).

### Price feed
The Portfolio page reads `st.session_state["price_lookup"]`.
Populate it in your data-fetch code before navigating to the page.
