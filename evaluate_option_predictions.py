import json, os, urllib.request, urllib.parse
from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo
from fyers_apiv3 import fyersModel

IST = ZoneInfo("Asia/Kolkata")
MARKET_OPEN = time(9, 15)
MARKET_CLOSE = time(15, 30)

def req(url, key, method="GET", payload=None):
    body = json.dumps(payload).encode() if payload is not None else None
    headers = {
        "apikey": key, "Authorization": "Bearer " + key,
        "Content-Type": "application/json", "Prefer": "return=representation"
    }
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    with urllib.request.urlopen(request, timeout=20) as response:
        raw = response.read().decode()
        return json.loads(raw) if raw else []

def evaluate():
    base = os.environ["SUPABASE_URL"].rstrip("/")
    key = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
    admin = os.environ.get("NMG_ADMIN_EMAIL", "rsgour2323@gmail.com").lower()
    app_id = os.environ["FYERS_APP_ID"]
    now_utc = datetime.now(timezone.utc)
    now_ist = now_utc.astimezone(IST)

    # Do not use overnight or after-hours quotes as intraday outcomes.
    if now_ist.weekday() >= 5 or not (MARKET_OPEN <= now_ist.time() <= MARKET_CLOSE):
        print("Outside NSE session; no evaluation attempted:", now_ist.isoformat())
        return

    # Find the shared token by metadata, not by a hard-coded admin email.
    # This survives account email changes and paginates beyond the first 100 users.
    token = None
    for page in range(1, 51):
        users_page = req(base + f"/auth/v1/admin/users?page={page}&per_page=100", key)
        page_users = users_page.get("users", []) if isinstance(users_page, dict) else []
        for user in page_users:
            candidate = ((user.get("app_metadata") or {}).get("nmg_fyers_access_token"))
            if candidate:
                token = candidate
                break
        if token or len(page_users) < 100:
            break
    if not token:
        raise RuntimeError("Shared FYERS token unavailable; Admin must connect/reconnect FYERS in NMG.")

    client = fyersModel.FyersModel(client_id=app_id, token=token, is_async=False, log_path="")
    query = urllib.parse.urlencode({
        "select": "id,created_at,market_date,symbol,option_type,start_premium,status",
        "status": "eq.pending", "order": "created_at.asc", "limit": "200"
    })
    predictions = req(base + "/rest/v1/nmg_option_predictions?" + query, key)
    print(f"Pending predictions fetched: {len(predictions)} at {now_ist.isoformat()}")
    evaluated_rows = 0
    missed_rows = 0

    for prediction in predictions:
        created = datetime.fromisoformat(prediction["created_at"].replace("Z", "+00:00"))
        age_minutes = (now_utc - created).total_seconds() / 60
        if age_minutes < 10:
            continue

        # A prediction belongs only to its original trading date. Never compare it
        # with the next day's option premium.
        same_session_date = prediction.get("market_date") == now_ist.date().isoformat()
        due_horizons = [h for h in (10, 15) if age_minutes >= h]
        for horizon in due_horizons:
            existing = req(
                base + "/rest/v1/nmg_option_prediction_evaluations?" +
                urllib.parse.urlencode({
                    "select": "id", "prediction_id": "eq." + prediction["id"],
                    "horizon_minutes": "eq." + str(horizon)
                }), key
            )
            if existing:
                continue

            if not same_session_date:
                evaluation = {
                    "prediction_id": prediction["id"], "horizon_minutes": horizon,
                    "evaluated_at": now_utc.isoformat(), "target_hit": False,
                    "direction_correct": False, "data_status": "missed_session",
                    "notes": "No same-session checkpoint was captured; next-session prices are intentionally not used."
                }
                req(base + "/rest/v1/nmg_option_prediction_evaluations", key, "POST", evaluation)
                missed_rows += 1
                continue

            # Five-minute cron is best-effort. If a horizon is over five minutes late,
            # record it as missed rather than mislabel a later quote as the requested slab.
            if age_minutes > horizon + 5:
                evaluation = {
                    "prediction_id": prediction["id"], "horizon_minutes": horizon,
                    "evaluated_at": now_utc.isoformat(), "target_hit": False,
                    "direction_correct": False, "data_status": "missed_checkpoint",
                    "notes": "No quote was captured within the five-minute checkpoint tolerance; later prices are not substituted."
                }
                req(base + "/rest/v1/nmg_option_prediction_evaluations", key, "POST", evaluation)
                missed_rows += 1
                continue

            # If the requested horizon would fall beyond market close, it is not a valid intraday target.
            from datetime import timedelta
            horizon_due = created.astimezone(IST) + timedelta(minutes=horizon)
            if horizon_due.time() > MARKET_CLOSE:
                evaluation = {
                    "prediction_id": prediction["id"], "horizon_minutes": horizon,
                    "evaluated_at": now_utc.isoformat(), "target_hit": False,
                    "direction_correct": False, "data_status": "market_closed",
                    "notes": "Requested horizon extends beyond NSE session; no after-hours/next-day quote used."
                }
                req(base + "/rest/v1/nmg_option_prediction_evaluations", key, "POST", evaluation)
                missed_rows += 1
                continue

            try:
                quote = client.quotes(data={"symbols": prediction["symbol"]})
                item = (quote.get("d") or [{}])[0].get("v") or {}
                actual = float(item.get("lp") or 0)
                if actual <= 0:
                    raise ValueError("FYERS quote did not contain a positive last price.")
                start = float(prediction["start_premium"])
                change = (actual / start - 1) * 100
                is_wait = prediction.get("option_type") == "WAIT"
                # This is a scheduler checkpoint, not proof that the target was touched at any
                # instant during the interval. GitHub Actions can start later than scheduled.
                evaluation = {
                    "prediction_id": prediction["id"], "horizon_minutes": horizon,
                    "evaluated_at": now_utc.isoformat(), "actual_premium": actual,
                    "actual_change_pct": round(change, 4),
                    "target_hit": None,
                    "direction_correct": None if is_wait else change > 0,
                    "data_status": "verified_wait_spot_checkpoint" if is_wait else "verified_checkpoint_quote",
                    "notes": ("WAIT evaluation: NIFTY spot movement recorded for research; no directional call is scored. " if is_wait else "") + "First available 5-minute workflow checkpoint after horizon; not an exact-minute or intrahorizon high/low measurement. No percentage target is counted until validated."
                }
                req(base + "/rest/v1/nmg_option_prediction_evaluations", key, "POST", evaluation)
                evaluated_rows += 1
            except Exception as exc:
                print("Quote unavailable for", prediction["id"], horizon, str(exc)[:200])

        evaluations = req(
            base + "/rest/v1/nmg_option_prediction_evaluations?select=horizon_minutes&prediction_id=eq." +
            prediction["id"], key
        )
        if {row["horizon_minutes"] for row in evaluations} >= {10, 15}:
            req(
                base + "/rest/v1/nmg_option_predictions?id=eq." + prediction["id"],
                key, "PATCH", {"status": "evaluated"}
            )

    print(f"Evaluator finished: {now_ist.isoformat()} | pending={len(predictions)} | checkpoints_saved={evaluated_rows} | missed={missed_rows}")

if __name__ == "__main__":
    evaluate()
