"""Send one end-of-session NIFTY forecast accuracy summary to Telegram."""
import json
from datetime import datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

from nmg_telegram import send_once

IST = ZoneInfo("Asia/Kolkata")
HISTORY = Path("reports/history")


def read_rows(path):
    rows = []
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return rows


def main():
    now = datetime.now(IST)
    if now.weekday() >= 5 or now.time() < time(15, 30):
        print("Accuracy summary waits until the NSE session is closed.")
        return

    today = now.date().isoformat()
    forecasts = [x for x in read_rows(HISTORY / "nifty-forecasts.jsonl")
                 if str(x.get("created_at_ist", "")).startswith(today)]
    evaluations = [x for x in read_rows(HISTORY / "nifty-evaluations.jsonl")
                   if str(x.get("evaluated_at_ist", "")).startswith(today)]
    scored = [x for x in evaluations if isinstance(x.get("direction_hit"), bool)]
    correct = sum(1 for x in scored if x["direction_hit"])
    range_scored = [x for x in evaluations if isinstance(x.get("range_hit"), bool)]
    range_hits = sum(1 for x in range_scored if x["range_hit"])
    pending = max(0, len(forecasts) - len(evaluations))

    report = {
        "market_date": today,
        "generated_at_ist": now.isoformat(),
        "forecast_count": len(forecasts),
        "evaluated_count": len(evaluations),
        "direction_scored_count": len(scored),
        "direction_correct_count": correct,
        "direction_accuracy_pct": round(100 * correct / len(scored), 2) if scored else None,
        "range_scored_count": len(range_scored),
        "range_hits": range_hits,
        "range_accuracy_pct": round(100 * range_hits / len(range_scored), 2) if range_scored else None,
        "pending_count": pending,
        "method_note": "Experimental 15-minute technical baseline; historical sample, not a guarantee or trading recommendation."
    }
    out = Path("reports/nifty-daily-accuracy.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    if not forecasts:
        print("No NIFTY forecasts recorded today; no accuracy message sent.")
        return
    direction_text = f"{correct}/{len(scored)} ({report['direction_accuracy_pct']}%)" if scored else "अभी पर्याप्त evaluated sample नहीं"
    range_text = f"{range_hits}/{len(range_scored)} ({report['range_accuracy_pct']}%)" if range_scored else "अभी उपलब्ध नहीं"
    message = (
        f"📊 NMG आज की NIFTY forecast रिपोर्ट — {today}\\n"
        f"कुल अनुमान: {len(forecasts)} | जाँचे गए: {len(evaluations)}\\n"
        f"दिशा सही: {direction_text}\\n"
        f"अनुमानित range hit: {range_text}\\n"
        f"बाकी pending: {pending}\\n"
        "नोट: यह historical experimental 15-मिनट technical baseline है, guaranteed signal नहीं।"
    )
    send_once("nifty-daily-accuracy:" + today, message)
    print("Daily NIFTY accuracy summary processed:", json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
