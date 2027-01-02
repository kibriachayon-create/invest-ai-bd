# INVEST-AI BD v6.0 — Personal DSE Investment Platform

Developer: **KIBRIA**  
Target: private, personal-use DSE research and portfolio decision-support application.

## Product principles

1. Keep the existing working data, scoring, database, portfolio and AI modules wherever they pass review. Redesign the experience; do not discard working functionality.
2. The homepage gives equal priority to the user's portfolio and new investment opportunities.
3. Show exactly 10 balanced stock recommendations per completed scan, with a prominent recommendation/analysis date and a separate latest market-data date.
4. Never label stale or fallback data as live/current. Display source, retrieval time, exchange trading date, freshness and verification state separately.
5. AI explanations must be grounded in retrieved DSE data, dated sources, current rules and the user's own recorded portfolio/trading history. The AI must not invent historical prices or regulatory rules.
6. Recommendations are decision support, not guarantees. Record entry range, target, invalidation/stop level, horizon, evidence, risk and confidence only when supported by data.

## Main navigation (five sections)

- **Overview** — today's Bangladesh date, DSE market status, last successful data update and age, compact market snapshot, portfolio summary, and latest Top 10 summary.
- **Investment Ideas** — dated Top 10 balanced recommendations; watchlist; individual stock research; technical/fundamental evidence and scan audit.
- **My Portfolio** — holdings, cost basis, market value, realised/unrealised P&L, concentration, dividends and evidence-based BUY / ADD / HOLD / REDUCE / SELL review.
- **Economic Intelligence** — Bangladesh and international macro/financial news with publication date, source, affected sectors, possible DSE transmission channel, scenario and uncertainty.
- **AI Assistant** — conversational interface using current market snapshot, historical DSE records, current sourced rules/news, saved recommendations and personal portfolio/trading history.

Detailed analytical tools (screener, institutional ownership, technical charts, AI performance) remain accessible as contextual drill-downs, not top-level destinations.

## Top 10 recommendation contract

Every scan must store:
- recommendation run ID and analysis timestamp in Asia/Dhaka;
- latest exchange trading date represented by the input data;
- source and retrieval timestamps, freshness and verification flags;
- the exact universe scanned, exclusions and exclusion reasons;
- deterministic component scores, data coverage and scoring version;
- 10 ranked eligible candidates when at least 10 genuinely qualify; otherwise show fewer and explain why rather than padding with weak/ineligible shares;
- evidence-backed thesis, entry zone, target, risk/invalidation level and intended horizon where calculable;
- subsequent 5-, 10- and 20-trading-session outcomes, with incomplete horizons marked pending.

Never mix recommendation date with market-data date. Preserve historical scans so old lists remain auditable and are not silently replaced.

## Data freshness and market status

- Current local date: Asia/Dhaka.
- Last successful provider/database update: actual recorded timestamp.
- Latest exchange trading date: maximum verified trading date in the relevant price dataset.
- Age: calculate from latest verified trading date, not the current date or cache refresh time.
- Market status: use provider status when valid, with DSE trading calendar/time fallback clearly identified.
- Display stale, missing, fallback/unverified and partial coverage warnings.

## Learning and evaluation

Start with transparent logging, not opaque self-modification:
- save every recommendation and its point-in-time input snapshot;
- evaluate only completed forward trading-session horizons;
- measure returns after transaction costs and compare against suitable market/sector benchmarks;
- report hit rate, average return, downside, drawdown and sample size;
- segment results by strategy, sector and market regime;
- only adjust model weights after adequate out-of-sample evidence and retain version history.

## Privacy and security

- Personal-use access only; retain the existing authentication mechanism until reviewed.
- Never commit API keys, passwords, database credentials or personal holdings.
- Confirm persistent database configuration and backups before schema migrations.
- Developer credit shown as **KIBRIA**.

## Delivery sequence

1. Repository audit, tests and data-integrity review.
2. Mobile-first shell, compact navigation and date/freshness/status header.
3. Consolidated Overview and dated Top 10.
4. Portfolio decision support.
5. AI Assistant with grounded retrieval and conversation context.
6. Economic Intelligence with cited, dated sources.
7. Prediction tracking and controlled learning/evaluation.
8. Deployment smoke test and rollback plan.

## Current baseline

At branch creation, main was at commit `c4516af1c6057685e4698c2e0886d8c5846ebc50` (2026-12-29). The README describes v4.9.0 and documents known data limitations. This document is a plan; no live data accuracy or recommendation performance is certified by it.
