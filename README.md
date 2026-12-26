# INVEST-AI BD v4.0.0

## Deploy
1. Back up your current GitHub repository.
2. Replace `app.py` and `requirements.txt` with these files.
3. Commit and push. Streamlit Cloud will redeploy automatically.
4. Keep the existing Streamlit secrets; never put keys in source code.

## Existing required secrets
```toml
GROQ_API_KEY = "your-existing-groq-key"
AI_ASSISTANT_PASSWORD = "your-private-password"
```

## Optional five-model comparison secrets
Add only the providers you have API access to:
```toml
OPENAI_API_KEY = "..."
ANTHROPIC_API_KEY = "..."
XAI_API_KEY = "..."
DEEPSEEK_API_KEY = "..."
GEMINI_API_KEY = "..."
```
Optional model overrides: `OPENAI_MODEL`, `ANTHROPIC_MODEL`, `XAI_MODEL`, `DEEPSEEK_MODEL`, `GEMINI_MODEL`. Defaults are defined in `app.py`; model availability can change by provider.

## Important behaviour
- Ranking analysis covers every eligible current-feed DSE symbol returned by BDShare (not capped at 100). The display selector only limits visible rows; CSV export contains the full ranking.
- Mutual funds are excluded by default. Fallback prices are excluded from ranking.
- Historical data is cached for six hours; current market feeds for one minute. Refresh clears the cache.
- Full-universe historical analysis can take several minutes and depends on BDShare availability/rate limits.
- Five-model comparison is optional and sends a compact stock-data snapshot to configured AI providers only after you press the button. Provider charges/limits may apply.
- Light/dark appearance is selectable in the sidebar.
- Watchlist is session-only (not persistent storage).

## Run locally
`pip install -r requirements.txt` then `streamlit run app.py`.

Educational research only. Historical indicators are backward-looking, and outputs are not buy/sell instructions or guarantees.
