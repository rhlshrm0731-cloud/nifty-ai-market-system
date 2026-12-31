import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import nmg_telegram


class AppNotificationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        root = Path(self.temp_dir.name)
        self.state_path = root / "app-alert-state.json"
        self.feed_path = root / "app-notifications.jsonl"
        self.state_patch = patch.object(nmg_telegram, "STATE_PATH", self.state_path)
        self.feed_patch = patch.object(nmg_telegram, "FEED_PATH", self.feed_path)
        self.state_patch.start()
        self.feed_patch.start()

    def tearDown(self):
        self.state_patch.stop()
        self.feed_patch.stop()
        self.temp_dir.cleanup()

    def test_alert_is_saved_once_without_external_credentials(self):
        self.assertEqual(nmg_telegram.send_once("nifty:one", "NIFTY big move"), "not_configured")
        self.assertEqual(nmg_telegram.send_once("nifty:one", "NIFTY big move"), "not_configured")
        rows = [json.loads(x) for x in self.feed_path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["message"], "NIFTY big move")
        self.assertIn("nifty:one", json.loads(self.state_path.read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
