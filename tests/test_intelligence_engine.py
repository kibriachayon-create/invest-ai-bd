"""Unit tests for deterministic recommendation evaluation."""
import unittest

from intelligence_engine import evaluate_recommendation, economic_sector_implications


class RecommendationEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.history = [
            {"date": "2027-01-02", "close": 100},
            {"date": "2027-01-03", "close": 102},
            {"date": "2027-01-04", "close": 98},
            {"date": "2027-01-05", "close": 110},
        ]

    def test_forward_horizon_uses_trading_rows(self):
        rec = {"created_at": "2027-01-02 10:00:00", "horizon_sessions": 2,
               "reference_price": 100, "stance": "BUY"}
        result = evaluate_recommendation(rec, self.history)
        self.assertEqual(result["status"], "EVALUATED")
        self.assertEqual(result["evaluated_on"], "2027-01-04")
        self.assertAlmostEqual(result["return_pct"], -2.0)

    def test_incomplete_horizon_remains_pending(self):
        rec = {"created_at": "2027-01-03", "horizon_sessions": 10,
               "reference_price": 102, "stance": "HOLD"}
        result = evaluate_recommendation(rec, self.history)
        self.assertEqual(result["status"], "PENDING")

    def test_avoid_call_is_scored_defensively(self):
        rec = {"created_at": "2027-01-02", "horizon_sessions": 2,
               "reference_price": 100, "stance": "AVOID"}
        result = evaluate_recommendation(rec, self.history)
        self.assertEqual(result["outcome"], "DEFENSIVE_CORRECT")

    def test_benchmark_relative_and_risk_metrics(self):
        rec = {"created_at": "2027-01-02", "horizon_sessions": 2,
               "reference_price": 100, "stance": "BUY"}
        benchmark = [
            {"date": "2027-01-02", "close": 100},
            {"date": "2027-01-03", "close": 101},
            {"date": "2027-01-04", "close": 102},
            {"date": "2027-01-05", "close": 103},
        ]
        result = evaluate_recommendation(rec, self.history, benchmark_history=benchmark)
        self.assertAlmostEqual(result["benchmark_return_pct"], 2.0)
        self.assertAlmostEqual(result["excess_return_pct"], -4.0)
        self.assertLess(result["max_drawdown_pct"], 0)
        self.assertIsNotNone(result["annualized_volatility_pct"])

    def test_macro_prompts_are_qualified(self):
        prompts = economic_sector_implications("Inflation", "8.5%")
        self.assertTrue(prompts)
        self.assertTrue(any("RMG" in item for item in prompts))


if __name__ == "__main__":
    unittest.main()
