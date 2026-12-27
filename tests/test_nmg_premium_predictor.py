import unittest
import pandas as pd
from nmg_premium_predictor import score_option_chain


def chain_rows(call_oi=1000, put_oi=1500, call_change=-10, put_change=30,
               call_volume=1000, put_volume=1300):
    rows = []
    for side, oi, change, volume in [
        ("CE", call_oi, call_change, call_volume),
        ("PE", put_oi, put_change, put_volume),
    ]:
        rows.append({
            "option_type": side, "strike": 22000, "ltp": 100,
            "oi": oi, "change_oi": change, "volume": volume,
            "bid_price": 99, "ask_price": 100, "symbol": side + "22000"
        })
    frame = pd.DataFrame(rows)
    frame.attrs["spot"] = 22010
    return frame


class PredictorScoringTests(unittest.TestCase):
    def test_bullish_confluence_returns_ce_with_reasons(self):
        result = score_option_chain(chain_rows())
        self.assertEqual(result["side"], "CE")
        self.assertIsNotNone(result["contract"])
        self.assertGreaterEqual(result["evidence"]["call_score"], 2)
        self.assertTrue(any("Evidence agreement" in x for x in result["reasons"]))

    def test_bearish_confluence_returns_pe(self):
        result = score_option_chain(chain_rows(
            call_oi=1600, put_oi=900, call_change=35, put_change=-5,
            call_volume=1400, put_volume=900))
        self.assertEqual(result["side"], "PE")
        self.assertEqual(result["contract"]["option_type"], "PE")

    def test_conflicting_evidence_returns_wait(self):
        result = score_option_chain(chain_rows(
            call_oi=1000, put_oi=1000, call_change=20, put_change=25,
            call_volume=1000, put_volume=1000))
        self.assertEqual(result["side"], "WAIT")
        self.assertIsNone(result["contract"])

    def test_wide_spread_forces_wait(self):
        frame = chain_rows()
        frame.loc[frame.option_type.eq("CE"), ["bid_price", "ask_price"]] = [90, 100]
        result = score_option_chain(frame)
        self.assertEqual(result["side"], "WAIT")
        self.assertTrue(any("2.5% तक spread" in x for x in result["reasons"]))

    def test_missing_columns_fail_safe_to_wait(self):
        result = score_option_chain(pd.DataFrame({"ltp": [100]}))
        self.assertEqual(result["side"], "WAIT")

    def test_missing_numeric_values_fail_safe_to_wait(self):
        frame = chain_rows()
        frame.loc[0, "oi"] = None
        result = score_option_chain(frame)
        self.assertEqual(result["side"], "WAIT")

    def test_crossed_bid_ask_fails_safe_to_wait(self):
        frame = chain_rows()
        frame.loc[0, ["bid_price", "ask_price"]] = [101, 100]
        result = score_option_chain(frame)
        self.assertEqual(result["side"], "WAIT")


if __name__ == "__main__":
    unittest.main()
