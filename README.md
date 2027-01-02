# INVEST-AI BD v5.0.0

Bangladesh DSE research and portfolio dashboard built with Streamlit and BDShare.

## Main features

- Main dashboard: market snapshot, technical ranking, stock explorer and research assistant. Shared navigation includes a persistent dark/light appearance toggle and responsive mobile layout.
- Market Intelligence (`pages/12_Market_Intelligence.py`): market breadth, chart studio, candlesticks/close charts, SMA/EMA/Bollinger overlays, RSI, MACD, stochastic, ATR, volume, chart drawing annotations, up-to-five-stock indexed comparison, technical screener and CSV exports.
- Top 10 Investment Picks (`pages/13_Top_10_Investment_Picks.py`): full provider trading-code/current-feed union scan, fundamental/technical/liquidity scoring, explicit eligibility checks, full scan audit trail, saved scan history and optional AI explanations.
- Financial Advisor (`pages/11_Financial_Advisor.py`): separate short-term and long-term research views.
- Stock Research (`pages/1_Stock_Research.py`): company details, chart, fundamentals, shareholding, news and on-demand AI advice.
- Portfolio and watchlist tools with SQLite or configured PostgreSQL persistence.
- AI Accuracy page evaluates only completed forward trading-session horizons; immature horizons remain pending.
- Personal Intelligence (`pages/14_Personal_Intelligence.py`): saved investment mandate, portfolio-aware Groq assistant, holding-by-holding portfolio review, multi-stock technical/fundamental comparison, recommendation journal, multi-horizon outcome tracking and source-stamped Bangladesh macro observations.

## Personal Intelligence workspace

The new Personal Intelligence workspace is additive and uses the existing database connection (SQLite or PostgreSQL). It creates four additive tables: `investment_profile`, `recommendation_ledger`, `recommendation_outcomes` and `economic_observations`.

- Investment mandate stores capital, risk preference, position-risk limit, short/long horizons and objective. The existing Financial Advisor pre-fills its capital, risk and short-term horizon controls from this saved profile. Personal transaction history is summarised using the portfolio's weighted-average cost convention and supplied to portfolio-aware AI analysis.
- Portfolio review uses current-trade-feed prices only; missing prices remain missing. AI review is optional and requires `GROQ_API_KEY`.
- Stock comparison evaluates up to five selected symbols with the existing technical and fundamental scoring engines. AI comparison is an evidence-constrained explanation, not a new numerical score.
- Recommendation journal stores stance, strategy, horizon, reference price, scenario levels, confidence, thesis, risks, model and data-as-of date. Combined Top 10 scan candidates can be saved as WATCH entries, and structured five-model stock predictions are saved as model-specific recommendations with the verified current-feed reference price.
- Learning evaluates each saved recommendation at 5/10/20/30/60/90/120/180/250 subsequent trading-session observations. Incomplete horizons remain pending. It records stock return, optional DSEX benchmark return, excess return, maximum drawdown, annualised volatility and a Sharpe-style proxy. Directional accuracy treats positive forward returns as correct for BUY/HOLD and negative returns as correct for SELL/REDUCE/AVOID; WATCH calls are excluded from directional scoring. Saved technical/fundamental evidence is bucketed to show descriptive historical pattern associations, which are passed to AI as sample-limited context. These metrics are descriptive and sample-size dependent, not validated forecasts.
- Bangladesh Bank inflation, USD/BDT, reserves, remittance and interest-rate pages are fetched directly on demand and cached for one hour. The pages are public HTML rather than a stable API, so retrieval is best-effort and each source's success/failure is shown. Source-stamped observations can also be entered individually or imported from CSV. Sector implications are qualitative scenario prompts, not measured causal estimates.
- Five-provider AI comparison supports ChatGPT/OpenAI, Claude/Anthropic, Grok/xAI, DeepSeek and Gemini. Each provider requires its own API key; unavailable providers are clearly marked, and ChatGPT's final synthesis runs only when the OpenAI call succeeds. Structured stock predictions from the five-model stock comparison are validated against the selected DSE symbols and saved to the existing AI Accuracy history.

Existing databases are migrated additively when the workspace is opened; existing portfolio and transaction tables are not replaced. Back up persistent databases before deploying schema changes.

## Combined Top 10 methodology

The current deterministic base score is:

`Fundamental 55% + Technical 30% + Liquidity 15%`

- Fundamental score uses the available EPS, P/E, NAV, ROE, ROA, debt/equity, operating cash flow, revenue growth, profit growth and dividend fields.
- P/E is accepted only from a record explicitly matched to the requested trading code.
- Negative debt/equity is treated as ambiguous and not rewarded.
- Fundamental coverage must be at least 70%, and EPS must be positive.
- Technical history requires at least 55 observations and must not be more than 10 calendar days stale.
- Liquidity uses the median of daily close × volume as a BDT proxy. It is not treated as verified exchange traded value.
- Fallback/unverified prices are not eligible for the Top 10.
- Ownership is not included in the score until comparable provider data can be verified.
- Scores and weights are initial research parameters, not historically validated predictors. Sector-specific valuation, reporting-period alignment and point-in-time backtesting remain future work.

The scan is sequential to avoid overwhelming BDShare. The discovered universe is the union of the provider trading-code list and current price feed; this does not independently prove every instrument is an ordinary listed equity. Instrument classification and complete exchange-wide coverage remain limitations.

## Data and provider limitations

- BDShare is the primary market-data source. Availability, historical coverage, response shape and update timing depend on the provider.
- Provider retrieval time is not necessarily the exchange's last-trade timestamp.
- Historical charting is daily, not tick-by-tick.
- Provider traded-value units are displayed as received until verified; the screener's close × volume liquidity metric is explicitly labelled a proxy.
- Fundamental units and reporting dates can vary by company. Generic score thresholds are not sector-adjusted.
- Missing data is not imputed. Candidates that fail eligibility are excluded and retained in the scan audit.
- AI explanations are optional and cannot change numerical scores or ranking. If Groq is unavailable, rule-based explanations are shown.

## Secrets

The single-provider personal assistant uses Groq. Multi-model comparison is optional and requires the relevant provider keys:

```toml
GROQ_API_KEY = "your-groq-key"
AI_ASSISTANT_PASSWORD = "your-private-password"

# Optional multi-model comparison keys
OPENAI_API_KEY = "your-openai-key"
ANTHROPIC_API_KEY = "your-anthropic-key"
XAI_API_KEY = "your-xai-key"
DEEPSEEK_API_KEY = "your-deepseek-key"
GEMINI_API_KEY = "your-gemini-key"

# Optional model overrides
OPENAI_MODEL = "gpt-6-luna"
ANTHROPIC_MODEL = "claude-haiku-5-5"
XAI_MODEL = "grok-4.7"
DEEPSEEK_MODEL = "deepseek-v4-flash"
GEMINI_MODEL = "gemini-3.8-flash"
```

API access is separate from consumer ChatGPT/Claude subscriptions and may be billed per token by each provider. Never commit API keys to the repository.

## Run locally

```bash
pip install -r requirements.txt
streamlit run app.py
```

## Tests

```bash
python -m pip install pandas numpy lxml requests
python -m unittest discover -s tests -v
```

GitHub Actions runs the scoring unit tests on feature-branch pushes and pull requests.

## Persistence

The repository's configured database connection supports SQLite by default and PostgreSQL when `DATABASE_URL` is configured. On ephemeral hosting, local SQLite data may be lost when the app container is rebuilt; use persistent storage or PostgreSQL for durable scan history.

## Release notes

### v5.0.0 — Personal Investment Intelligence expansion
- Added persistent personal investment mandate and portfolio-aware AI review.
- Added multi-provider AI comparison with explicit provider status and ChatGPT synthesis.
- Added multi-stock fundamental/technical comparison.
- Added recommendation journal and 5–250-session forward outcome tracking, including Top 10 WATCH entries and model-specific structured predictions.
- Added optional DSEX-relative return, drawdown, volatility, Sharpe-style metrics and stance-aware directional accuracy.
- Added personal transaction-history analysis and evidence-bucket historical pattern insights.
- Added live best-effort Bangladesh Bank macro page retrieval, source-stamped CSV import and qualitative sector transmission prompts.
- Added shared dark/light theme switching.

### v4.9.0 — Market & Investment Intelligence foundation
- Added a chart-first Market Intelligence page.
- Added deterministic combined scoring and full scan orchestration.
- Added Top 10 Investment Picks with coverage-aware eligibility.
- Added saved scan runs and optional evidence-constrained AI explanations.
- Standardized shared technical indicators.
- Fixed symbol-specific P/E matching in the advisor.
- Repaired ownership scan, portfolio risk, provider call and saved AI advice integration points.
- Excluded incomplete prediction horizons from AI accuracy results.

Educational research and decision support only. This application does not provide guaranteed forecasts or personalized financial advice.
