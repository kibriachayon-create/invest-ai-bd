# ai_context.py
from db import portfolio_summary


def build_portfolio_context(price_lookup: dict) -> str:
    summary = portfolio_summary(price_lookup)
    lines = [
        "### User's current portfolio (context for your answer)",
        f"Total cost: {summary['total_cost']}",
        f"Total market value: {summary['total_market_value']}",
        f"Unrealized P/L: {summary['total_unrealized_pl']}",
        f"Realized P/L: {summary['total_realized_pl']}",
        f"Positions: {summary['position_count']}",
        "",
        "| Symbol | Qty | Avg Cost | Price | Market Value | Unrealized P/L |",
        "|---|---|---|---|---|---|",
    ]
    for r in summary["rows"]:
        lines.append(
            f"| {r['symbol']} | {r['quantity']} | {r['avg_cost']} | "
            f"{r['price']} | {r['market_value']} | {r['unrealized_pl']} |"
        )
    return "\n".join(lines)


def enrich_prompt(user_prompt: str, price_lookup: dict) -> str:
    ctx = build_portfolio_context(price_lookup)
    return f"{ctx}\n\n### User question\n{user_prompt}"