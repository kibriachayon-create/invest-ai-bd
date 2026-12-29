def check_portfolio_risks(summary: dict, max_weight_pct: float = 25.0):
    alerts = []
    total_mv = summary.get("total_market_value") or 0.0
    if total_mv <= 0:
        return alerts

    for row in summary.get("rows", []):
        mv = row.get("market_value") or 0.0
        weight = (mv / total_mv) * 100.0
        if weight > max_weight_pct:
            alerts.append(
                f"{row['symbol']} is {weight:.1f}% of market value (limit {max_weight_pct}%)."
            )
        upl = row.get("unrealized_pl")
        cost = row.get("total_cost") or 0.0
        if upl is not None and cost > 0 and upl / cost <= -0.15:
            alerts.append(
                f"{row['symbol']} is down {abs(upl / cost) * 100:.1f}% — stop-loss review."
            )
    return alerts


def check_risk_rules(summary: dict, max_weight_pct: float = 25.0):
    """Compatibility adapter for the Portfolio page's structured warning UI."""
    return [{"level": "warning", "message": message}
            for message in check_portfolio_risks(summary, max_weight_pct=max_weight_pct)]
