"""Persistent in-app notification feed for NMG market alerts."""
import json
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


def send_once(alert_key, message):
    """Append one deduplicated alert to the NMG app notification feed."""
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
    return "saved"
