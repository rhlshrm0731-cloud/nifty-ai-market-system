import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

import nmg_telegram


class TelegramNotificationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.state_path = Path(self.temp_dir.name) / "telegram-alert-state.json"
        self.path_patch = patch.object(nmg_telegram, "STATE_PATH", self.state_path)
        self.path_patch.start()

    def tearDown(self):
        self.path_patch.stop()
        self.temp_dir.cleanup()

    def test_missing_credentials_does_not_send(self):
        with patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "", "TELEGRAM_CHAT_ID": ""}):
            self.assertEqual(nmg_telegram.send_once("missing-creds", "test"), "not_configured")

    def test_successful_alert_is_deduplicated(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"ok": true}'
        with patch.dict(os.environ, {
            "TELEGRAM_BOT_TOKEN": "test-token",
            "TELEGRAM_CHAT_ID": "12345",
        }), patch.object(nmg_telegram.urllib.request, "urlopen", return_value=response) as send:
            self.assertEqual(nmg_telegram.send_once("same-alert", "NMG test"), "sent")
            self.assertEqual(nmg_telegram.send_once("same-alert", "NMG test"), "already_sent")
            self.assertEqual(send.call_count, 1)

        saved = json.loads(self.state_path.read_text(encoding="utf-8"))
        self.assertIn("same-alert", saved)


if __name__ == "__main__":
    unittest.main()
