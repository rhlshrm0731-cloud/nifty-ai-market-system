import unittest
from option_chain import compare_30m_snapshots


def snapshot(spot, call_oi, put_oi, ce=100.0, pe=110.0):
    return {
        "spot": spot, "call_oi": call_oi, "put_oi": put_oi,
        "contracts": {
            "NIFTYCE22000": {"type": "CE", "strike": 22000, "ltp": ce, "oi": 1000},
            "NIFTYPE22000": {"type": "PE", "strike": 22000, "ltp": pe, "oi": 1500},
        },
    }


class ThirtyMinuteReportTests(unittest.TestCase):
    def test_bullish_spot_and_put_oi_confirmation(self):
        result = compare_30m_snapshots(snapshot(22000, 1000, 1500), snapshot(22100, 990, 1600, 110, 100))
        self.assertEqual(result["signal"], "तेजी का झुकाव")
        self.assertAlmostEqual(result["spot_move_pct"], 100 / 22000 * 100)
        self.assertAlmostEqual(result["put_oi_change_pct"], 100 / 1500 * 100)
        self.assertAlmostEqual(result["ce_premium_median_pct"], 10.0)
        self.assertAlmostEqual(result["pe_premium_median_pct"], -10 / 110 * 100)
        self.assertEqual(result["common_contracts"], 2)
        self.assertGreater(result["pcr_change_pct"], 0)

    def test_bearish_spot_and_call_oi_confirmation(self):
        result = compare_30m_snapshots(snapshot(22000, 1000, 1500), snapshot(21900, 1100, 1490))
        self.assertEqual(result["signal"], "मंदी का झुकाव")
        self.assertEqual(result["call_oi_change"], 100)

    def test_conflicting_or_flat_evidence_is_neutral(self):
        result = compare_30m_snapshots(snapshot(22000, 1000, 1500), snapshot(22000, 1100, 1600))
        self.assertEqual(result["signal"], "मिला-जुला / साइडवेज")

    def test_missing_contract_and_zero_baseline_are_not_fabricated(self):
        old = {"spot": None, "call_oi": 0, "put_oi": None, "contracts": {}}
        new = {"spot": 22100, "call_oi": 10, "put_oi": 20, "contracts": {}}
        result = compare_30m_snapshots(old, new)
        self.assertIsNone(result["spot_move_pct"])
        self.assertIsNone(result["call_oi_change_pct"])
        self.assertIsNone(result["put_oi_change_pct"])
        self.assertIsNone(result["ce_premium_median_pct"])
        self.assertEqual(result["common_contracts"], 0)


if __name__ == "__main__":
    unittest.main()
