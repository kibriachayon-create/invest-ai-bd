"""Unit tests for deterministic recommendation evaluation."""
import os
import tempfile
import unittest

import db
import intelligence_engine as intel
from intelligence_engine import evaluate_recommendation, economic_sector_implications, extract_structured_predictions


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

    def test_sqlite_profile_recommendation_and_outcome_roundtrip(self):
        original_path = db.DB_PATH
        try:
            with tempfile.TemporaryDirectory() as temp_dir:
                db.DB_PATH = os.path.join(temp_dir, "test_invest.db")
                db.init_db()
                intel.init_intelligence_schema()
                db.add_transaction("SQURPHARMA", "BUY", "2027-01-01", 100, 10, fees=10)
                db.add_transaction("SQURPHARMA", "SELL", "2027-01-11", 120, 10, fees=10)
                trade_summary = intel.personal_trading_summary()
                self.assertEqual(trade_summary["closed_sell_events"], 1)
                self.assertEqual(trade_summary["directional_win_rate_pct"], 100.0)
                self.assertAlmostEqual(trade_summary["total_realized_pl_bdt"], 180.0)
                intel.save_profile({"capital_bdt": 50000, "risk_preference": "Moderate"})
                self.assertEqual(intel.load_profile()["capital_bdt"], "50000")
                recommendation_id = intel.record_recommendation({
                    "symbol": "SQURPHARMA", "strategy": "SHORT_TERM", "stance": "BUY",
                    "horizon_sessions": 10, "reference_price": 100,
                    "model_name": "Unit Test Model", "thesis": "Test evidence",
                    "evidence": [{"Technical Score": 82, "Fundamental Score": 75, "RSI": 55, "Volume Ratio": 1.5}],
                })
                self.assertIsNotNone(recommendation_id)
                self.assertEqual(len(intel.list_recommendations()), 1)
                intel.persist_outcome(recommendation_id, 5, {
                    "status": "EVALUATED", "evaluated_on": "2027-01-10",
                    "entry_price": 100, "exit_price": 105, "return_pct": 5,
                    "benchmark_return_pct": 2, "excess_return_pct": 3,
                    "max_drawdown_pct": -1, "annualized_volatility_pct": 20,
                    "sharpe_ratio": 1.2, "outcome": "POSITIVE",
                })
                summary = intel.outcome_summary()
                self.assertEqual(summary[0]["evaluated"], 1)
                self.assertEqual(summary[0]["scored_count"], 1)
                self.assertEqual(summary[0]["correct_count"], 1)
                self.assertAlmostEqual(summary[0]["avg_excess_return"], 3)
                patterns = intel.historical_pattern_insights()
                self.assertTrue(any(p["feature"] == "Technical Score" and p["bucket"] == "High (≥80)" for p in patterns))
        finally:
            db.DB_PATH = original_path

    def test_prediction_parser_rejects_unrequested_symbols(self):
        payload = '{"predictions":[{"symbol":"SQURPHARMA","rank":1,"stance":"BUY","reason":"trend"},{"symbol":"FAKE","rank":2,"stance":"BUY"}]}'
        rows = extract_structured_predictions(payload, ["SQURPHARMA"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["symbol"], "SQURPHARMA")
        self.assertIn("BUY", rows[0]["remark"])

    def test_macro_prompts_are_qualified(self):
        prompts = economic_sector_implications("Inflation", "8.5%")
        self.assertTrue(prompts)
        self.assertTrue(any("RMG" in item for item in prompts))


if __name__ == "__main__":
    unittest.main()
