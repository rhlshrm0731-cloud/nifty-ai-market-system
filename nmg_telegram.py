"""Telegram delivery with persistent deduplication for NMG market alerts."""
import json
import os
import urllib.parse
import urllib.request
from pathlib import Path

STATE_PATH = Path("reports/history/telegram-alert-state.json")


def _load_state():
    try:
        data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def send_once(alert_key, message):
    """Send one Telegram message per alert key; return a clear status string."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        print("NMG Telegram: not configured; set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID.")
        return "not_configured"

    state = _load_state()
    if alert_key in state:
        return "already_sent"

    body = urllib.parse.urlencode({
        "chat_id": chat_id,
        "text": str(message)[:4000],
        "disable_web_page_preview": "true",
    }).encode("utf-8")
    request = urllib.request.Request(
        "https://api.telegram.org/bot" + token + "/sendMessage",
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            result = json.loads(response.read().decode("utf-8"))
        if not result.get("ok"):
            raise RuntimeError(str(result)[:300])
    except Exception as exc:
        print("NMG Telegram delivery failed:", str(exc)[:250])
        return "failed"

    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    state[alert_key] = {
        "sent_at_utc": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
        "message_preview": str(message)[:180],
    }
    STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    print("NMG Telegram sent:", alert_key)
    return "sent"
