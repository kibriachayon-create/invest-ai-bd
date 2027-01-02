"""Best-effort live retrieval of official Bangladesh Bank macro tables.

The source pages are public HTML rather than a documented stable JSON API. Parsing is
therefore defensive: source tables are displayed as published, and failures are visible.
"""
from __future__ import annotations

from datetime import datetime, timezone
from io import StringIO

import pandas as pd
import requests

SOURCES = {
    "Inflation": {
        "url": "https://www.bb.org.bd/en/index.php/econdata/inflation",
        "keywords": ("point to point", "monthly average"),
    },
    "USD/BDT Exchange Rate": {
        "url": "https://www.bb.org.bd/en/index.php/econdata/exchangerate",
        "keywords": ("usd", "bid rate"),
    },
    "Foreign Exchange Reserves": {
        "url": "https://www.bb.org.bd/en/index.php/econdata/intreserve",
        "keywords": ("foreign exchange reserves", "bpm6"),
    },
    "Remittance": {
        "url": "https://www.bb.org.bd/en/index.php/econdata/wageremitance",
        "keywords": ("remittances", "million us dollar"),
    },
    "Interest Rates": {
        "url": "https://www.bb.org.bd/en/index.php/econdata/intrate",
        "keywords": ("weighted average interest rate", "bank rate"),
    },
}


def parse_html_tables(html: str) -> list[pd.DataFrame]:
    """Parse non-empty HTML tables and flatten multi-row headers for display."""
    html_text = str(html)
    if "<table" not in html_text.lower():
        return []
    try:
        tables = pd.read_html(StringIO(html_text), flavor="lxml")
    except ValueError:
        return []
    output = []
    for frame in tables:
        if frame.empty:
            continue
        frame = frame.copy()
        if isinstance(frame.columns, pd.MultiIndex):
            frame.columns = [
                " / ".join(str(part).strip() for part in col if str(part).strip() and not str(part).startswith("Unnamed"))
                for col in frame.columns
            ]
        else:
            frame.columns = [str(col).strip() for col in frame.columns]
        frame = frame.dropna(how="all")
        if not frame.empty:
            output.append(frame)
    return output


def _select_relevant_table(tables: list[pd.DataFrame], keywords: tuple[str, ...]) -> pd.DataFrame | None:
    if not tables:
        return None
    ranked = []
    for frame in tables:
        searchable = (" ".join(map(str, frame.columns)) + " " + frame.astype(str).to_string(index=False)).lower()
        score = sum(1 for word in keywords if word in searchable)
        ranked.append((score, frame))
    ranked.sort(key=lambda item: item[0], reverse=True)
    return ranked[0][1] if ranked and ranked[0][0] > 0 else tables[-1]


def _fetch_one(name: str, config: dict, timeout: int, headers: dict, fetched_at: str) -> dict:
    try:
        response = requests.get(config["url"], headers=headers, timeout=timeout)
        response.raise_for_status()
        tables = parse_html_tables(response.text)
        selected = _select_relevant_table(tables, config["keywords"])
        if selected is None:
            raise ValueError("No data table found on the official page.")
        return {
            "status": "LIVE_SOURCE",
            "url": config["url"],
            "fetched_at": fetched_at,
            "table": selected,
            "tables_found": len(tables),
        }
    except Exception as exc:
        return {
            "status": "UNAVAILABLE",
            "url": config["url"],
            "fetched_at": fetched_at,
            "error": f"{type(exc).__name__}: {exc}",
        }


def fetch_official_macro_data(timeout: int = 12) -> dict:
    """Fetch latest visible tables concurrently; each source fails independently."""
    from concurrent.futures import ThreadPoolExecutor

    headers = {"User-Agent": "INVEST-AI-BD/5.0 (personal research dashboard)"}
    fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with ThreadPoolExecutor(max_workers=min(5, len(SOURCES))) as pool:
        futures = {
            name: pool.submit(_fetch_one, name, config, timeout, headers, fetched_at)
            for name, config in SOURCES.items()
        }
        return {name: futures[name].result() for name in SOURCES}
