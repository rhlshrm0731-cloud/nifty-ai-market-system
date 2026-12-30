"""Persistent NMG alert feed plus optional Telegram push delivery."""
import json
import os
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

STATE_PATH = Path("reports/history/app-alert-state.json")
FEED_PATH = Path("reports/app-notifications.jsonl")
IST = ZoneInfo("Asia/Kolkata")


def _load_state():
    try:
        data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _send_telegram(message):
    token = os.environ.get("NMG_TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("NMG_TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        print("Telegram push not configured; alert remains in NMG app feed.")
        return "not_configured"
    payload = urllib.parse.urlencode({
        "chat_id": chat_id,
        "text": str(message)[:4000],
        "disable_web_page_preview": "true",
    }).encode("utf-8")
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=payload,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            result = json.loads(response.read().decode("utf-8"))
        if not result.get("ok"):
            raise RuntimeError(str(result)[:500])
        print("NMG Telegram alert delivered.")
        return "sent"
    except Exception as exc:
        print("NMG Telegram delivery failed:", str(exc)[:300])
        return "failed"


def send_once(alert_key, message):
    """Save one deduplicated app alert and send it to Telegram when configured."""
    state = _load_state()
    if alert_key in state:
        return "already_saved"
    now = datetime.now(IST).isoformat()
    item = {
        "id": str(alert_key),
        "created_at_ist": now,
        "message": str(message)[:4000],
        "category": str(alert_key).split(":", 1)[0],
    }
    FEED_PATH.parent.mkdir(parents=True, exist_ok=True)
    with FEED_PATH.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(item, ensure_ascii=False) + "\n")
    state[alert_key] = {"created_at_ist": now}
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    print("NMG app notification saved:", alert_key)
    _send_telegram(message)
    return "saved"
