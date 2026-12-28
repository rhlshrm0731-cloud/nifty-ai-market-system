import unittest

from nmg_30m_scenario import get_direction, median_change, private_cipher


class TestNMG30MinuteScenario(unittest.TestCase):
    def test_bullish_requires_multiple_confirmations(self):
        direction, score, evidence = get_direction(0.12, 0.8, -0.1, 2.0, -1.0)
        self.assertEqual(direction, "UP")
        self.assertGreaterEqual(score, 2)
        self.assertTrue(evidence)

    def test_bearish_requires_multiple_confirmations(self):
        direction, score, evidence = get_direction(-0.12, -0.1, 0.8, -1.0, 2.0)
        self.assertEqual(direction, "DOWN")
        self.assertLessEqual(score, -2)
        self.assertTrue(evidence)

    def test_missing_or_conflicting_data_does_not_create_50_50_signal(self):
        direction, score, evidence = get_direction(None, None, None, None, None)
        self.assertEqual(direction, "SIDEWAYS")
        self.assertEqual(score, 0)
        self.assertEqual(evidence, [])

    def test_contract_premium_median_uses_only_common_contracts(self):
        before = {"A": {"type": "CE", "ltp": 100}, "B": {"type": "PE", "ltp": 50}}
        after = {"A": {"type": "CE", "ltp": 110}, "B": {"type": "PE", "ltp": 45},
                 "C": {"type": "CE", "ltp": 25}}
        self.assertAlmostEqual(median_change(before, after, "CE"), 10.0)
        self.assertAlmostEqual(median_change(before, after, "PE"), -10.0)

    def test_private_archive_cipher_round_trip(self):
        cipher = private_cipher("test-service-secret")
        payload = b'{"forecasts":[],"evaluations":[]}'
        self.assertEqual(cipher.decrypt(cipher.encrypt(payload)), payload)


if __name__ == "__main__":
    unittest.main()
