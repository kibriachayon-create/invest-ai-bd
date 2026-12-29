import unittest
import numpy as np
import pandas as pd

from combined_scoring import match_pe_row, extract_fundamentals, score_fundamentals, score_technicals, calculate_candidate, rank_candidates
from advisor_engine import extract_fundamentals as extract_advisor_fundamentals


class CombinedScoringTests(unittest.TestCase):
    def test_pe_is_matched_by_symbol_not_first_row(self):
        data = pd.DataFrame([
            {"trading_code": "AAA", "P/E": 8.5},
            {"trading_code": "BBB", "P/E": 19.0},
        ])
        self.assertEqual(match_pe_row(data, "BBB")["p/e"], 19.0)
        self.assertEqual(match_pe_row(data, "CCC"), {})

    def test_pe_table_without_symbol_is_not_assigned(self):
        self.assertEqual(match_pe_row(pd.DataFrame([{"P/E": 7.0}, {"P/E": 9.0}]), "AAA"), {})
        metrics = extract_advisor_fundamentals({"EPS": 1.2}, pd.DataFrame([{"P/E": 7.0}]), "AAA")
        self.assertTrue(np.isnan(metrics["pe"]))

    def test_advisor_pe_is_symbol_matched(self):
        data = pd.DataFrame([
            {"trading_code": "AAA", "P/E": 8.5},
            {"trading_code": "BBB", "P/E": 19.0},
        ])
        metrics = extract_advisor_fundamentals({"EPS": 1.2}, data, "BBB")
        self.assertEqual(metrics["pe"], 19.0)

    def test_negative_debt_equity_does_not_receive_points(self):
        values = {"eps": 5, "pe": 10, "nav": 50, "roe": 15, "roa": 5,
                  "debt_equity": -1, "operating_cash_flow": 100,
                  "revenue_growth": 12, "profit_growth": 14, "dividend": 5}
        scored = score_fundamentals(values)
        self.assertIn("debt_equity", scored["missing"])
        self.assertEqual(scored["coverage"], 90)

    def test_low_fundamental_coverage_is_not_eligible(self):
        scored = score_fundamentals({"eps": 2, "pe": 10})
        self.assertFalse(scored["eligible_coverage"])

    def test_technical_score_requires_minimum_history(self):
        history = pd.DataFrame({"close": np.linspace(10, 20, 30), "volume": np.full(30, 1000)})
        scored = score_technicals(history)
        self.assertFalse(scored["eligible"])
        self.assertIsNone(scored["score"])

    def test_rank_is_deterministic_and_excludes_ineligible(self):
        rows = [
            {"symbol":"BBB","eligible":True,"combined_score":80,"fundamental_coverage":80,"liquidity_score":60},
            {"symbol":"AAA","eligible":True,"combined_score":80,"fundamental_coverage":90,"liquidity_score":50},
            {"symbol":"CCC","eligible":False,"combined_score":99,"fundamental_coverage":100,"liquidity_score":90},
        ]
        ranked = rank_candidates(rows)
        self.assertEqual(ranked["symbol"].tolist(), ["AAA", "BBB"])


if __name__ == "__main__":
    unittest.main()
