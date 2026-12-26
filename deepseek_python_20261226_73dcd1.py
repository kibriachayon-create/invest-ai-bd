# risk.py
def check_risk_rules(
    summary: dict,
    max_single_pct=25.0,
    max_sector_pct=40.0,
    stop_loss_pct=-15.0,
    sector_map=None,
):
    warnings = []
    total_mv = summary.get("total_market_value") or 0.0
    sector_map = sector_map or {}

    if total_mv <= 0:
        return warnings

    sector_exposure = {}
    for r in summary["rows"]:
        mv = r.get("market_value")
        if not mv:
            continue
        sym = r["symbol"]
        pct = mv / total_mv * 100
        if pct > max_single_pct:
            warnings.append(
                {
                    "level": "warn",
                    "symbol": sym,
                    "message": f"{sym} is {pct:.1f}% of portfolio (limit {max_single_pct}%)",
                }
            )
        sector = sector_map.get(sym, "Unknown")
        sector_exposure[sector] = sector_exposure.get(sector, 0.0) + mv

        upl_pct = None
        if r.get("unrealized_pl") is not None and r.get("total_cost"):
            upl_pct = r["unrealized_pl"] / r["total_cost"] * 100
        if upl_pct is not None and upl_pct < stop_loss_pct:
            warnings.append(
                {
                    "level": "stop",
                    "symbol": sym,
                    "message": f"{sym} down {upl_pct:.1f}% (stop-loss {stop_loss_pct}%)",
                }
            )

    for sector, mv in sector_exposure.items():
        pct = mv / total_mv * 100
        if pct > max_sector_pct:
            warnings.append(
                {
                    "level": "warn",
                    "symbol": None,
                    "message": f"Sector '{sector}' is {pct:.1f}% of portfolio (limit {max_sector_pct}%)",
                }
            )

    return warnings