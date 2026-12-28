"""NMG 30-minute forecast-first engine.

GitHub Actions polls FYERS approximately every five minutes during NSE hours.
Each half-hour slot gets a prediction BEFORE its next 30-minute outcome; the
next due run evaluates it against the observed NIFTY spot and stores the score.
"""
import base64
import hashlib
import json
import os
import urllib.request
from cryptography.fernet import Fernet, InvalidToken
from datetime import datetime, time, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from fyers_apiv3 import fyersModel

IST = ZoneInfo("Asia/Kolkata")
OUT = Path("reports")
HISTORY = OUT / "history"
OUT.mkdir(exist_ok=True)
HISTORY.mkdir(exist_ok=True)
SNAPSHOTS = HISTORY / "nifty-option-snapshots.jsonl"
PRIVATE_STORE = HISTORY / "nifty-30m-private.enc"
REPORT = OUT / "nifty-30m-scenario.json"
OPEN = time(9, 15)
CLOSE = time(15, 30)


def rest(url, key):
    req = urllib.request.Request(url, headers={"apikey": key, "Authorization": "Bearer " + key})
    with urllib.request.urlopen(req, timeout=25) as response:
        raw = response.read().decode()
        return json.loads(raw) if raw else {}


def shared_token(base, key):
    for page in range(1, 51):
        data = rest(base + f"/auth/v1/admin/users?page={page}&per_page=100", key)
        users = data.get("users", []) if isinstance(data, dict) else []
        for user in users:
            token = ((user.get("app_metadata") or {}).get("nmg_fyers_access_token"))
            if token:
                return token
        if len(users) < 100:
            break
    raise RuntimeError("Admin का shared FYERS token Supabase में नहीं मिला।")


def read_jsonl(path):
    rows = []
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                rows.append(json.loads(line))
            except ValueError:
                pass
    return rows


def append_jsonl(path, item):
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(item, ensure_ascii=False) + "\n")


def private_cipher(service_key):
    derived = base64.urlsafe_b64encode(hashlib.sha256(service_key.encode("utf-8")).digest())
    return Fernet(derived)


def load_private(path, service_key):
    if not path.exists():
        return {"forecasts": [], "evaluations": []}
    try:
        payload = private_cipher(service_key).decrypt(path.read_bytes())
        data = json.loads(payload.decode("utf-8"))
        return {"forecasts": data.get("forecasts", []), "evaluations": data.get("evaluations", [])}
    except (InvalidToken, ValueError, OSError):
        raise RuntimeError("Encrypted admin forecast history cannot be decrypted; refusing to overwrite it.")


def save_private(path, service_key, forecasts, evaluations):
    payload = json.dumps({"forecasts": forecasts, "evaluations": evaluations},
                         ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    path.write_bytes(private_cipher(service_key).encrypt(payload))


def pct(new, old):
    return ((new / old) - 1.0) * 100 if old not in (None, 0) and new is not None else 0.0


def get_direction(spot_change, put_change, call_change):
    # Price action gets the largest weight; OI is confirmation, not a standalone signal.
    score = 0
    score += 2 if spot_change > 0.04 else -2 if spot_change < -0.04 else 0
    score += 1 if put_change > 0 else -1 if put_change < 0 else 0
    score += -1 if call_change > 0 else 1 if call_change < 0 else 0
    if score >= 2:
        return "UP", score
    if score <= -2:
        return "DOWN", score
    return "SIDEWAYS", score


def main():
    now = datetime.now(timezone.utc).astimezone(IST)
    if now.weekday() >= 5 or not (OPEN <= now.time() <= CLOSE):
        print("NSE session बंद है; कोई नया snapshot नहीं:", now.isoformat())
        return

    base = os.environ["SUPABASE_URL"].rstrip("/")
    service_key = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
    app_id = os.environ["FYERS_APP_ID"]
    token = shared_token(base, service_key)
    client = fyersModel.FyersModel(client_id=app_id, token=token, is_async=False, log_path="")
    response = client.optionchain(data={"symbol": "NSE:NIFTY50-INDEX", "strikecount": 30, "timestamp": "", "greeks": "1"})
    if not isinstance(response, dict) or response.get("s") != "ok":
        raise RuntimeError("FYERS Option Chain response valid नहीं है: " + str(response)[:350])
    data = response.get("data") or {}
    rows = data.get("optionsChain") or []
    spot = float(data.get("underlyingValue") or 0)
    call_oi = float(data.get("callOi") or 0)
    put_oi = float(data.get("putOi") or 0)
    contracts = {}
    for row in rows:
        kind = str(row.get("option_type") or "").upper()
        symbol = str(row.get("symbol") or "")
        if kind in ("CE", "PE") and symbol and row.get("ltp") is not None:
            contracts[symbol] = {"type": kind, "strike": row.get("strike_price"),
                                 "ltp": float(row["ltp"]), "oi": float(row.get("oi") or 0)}
    if spot <= 0 or not contracts:
        raise RuntimeError("FYERS से NIFTY spot या option contracts नहीं मिले।")

    snapshot = {"timestamp_ist": now.isoformat(), "market_date": now.date().isoformat(),
                "spot": spot, "call_oi": call_oi, "put_oi": put_oi, "contracts": contracts}
    append_jsonl(SNAPSHOTS, snapshot)
    snapshots = [x for x in read_jsonl(SNAPSHOTS) if x.get("market_date") == now.date().isoformat()]
    snapshots = snapshots[-180:]

    private_data = load_private(PRIVATE_STORE, service_key)
    forecasts = private_data["forecasts"]
    evaluations = private_data["evaluations"]
    evaluated_ids = {x.get("forecast_id") for x in evaluations}
    latest_eval = None

    # Evaluate prior forecasts once the full 30-minute horizon has elapsed.
    for forecast in forecasts:
        fid = forecast.get("forecast_id")
        if fid in evaluated_ids:
            continue
        try:
            target = datetime.fromisoformat(forecast["target_time_ist"])
            age = (now - target).total_seconds() / 60
            if age < 0 or age > 60:
                continue
            eligible = [x for x in snapshots if datetime.fromisoformat(x["timestamp_ist"]) >= target]
            if not eligible:
                continue
            actual = eligible[0]
            actual_spot = float(actual["spot"])
            change = actual_spot - float(forecast["entry_spot"])
            actual_dir = "UP" if change > 0 else "DOWN" if change < 0 else "SIDEWAYS"
            predicted_dir = forecast["predicted_direction"]
            hit = (predicted_dir == "SIDEWAYS" and abs(change) <= float(forecast["sideways_band_points"])) or (predicted_dir == actual_dir)
            low, high = float(forecast["predicted_low"]), float(forecast["predicted_high"])
            evaluation = {
                "forecast_id": fid, "forecast_time_ist": forecast["forecast_time_ist"],
                "evaluated_at_ist": now.isoformat(), "actual_time_ist": actual["timestamp_ist"],
                "entry_spot": forecast["entry_spot"], "actual_spot": actual_spot,
                "actual_change_points": round(change, 2), "actual_direction": actual_dir,
                "predicted_direction": predicted_dir, "direction_hit": bool(hit),
                "range_hit": bool(low <= actual_spot <= high),
                "absolute_error_points": round(abs(actual_spot - float(forecast["predicted_spot"])), 2),
                "evaluation_note": ("अनुमान की दिशा/sideways सीमा सही रही।" if hit else "अनुमान की दिशा वास्तविक चाल से अलग रही।"),
            }
            evaluations.append(evaluation)
            evaluated_ids.add(fid)
            latest_eval = evaluation
        except (KeyError, ValueError, TypeError):
            continue

    # Create one prediction near each half-hour boundary after 9:15.
    minutes = int((now - now.replace(hour=9, minute=15, second=0, microsecond=0)).total_seconds() / 60)
    slot = minutes // 30
    slot_start = now.replace(hour=9, minute=15, second=0, microsecond=0)
    boundary = slot_start.timestamp() + slot * 30 * 60
    boundary_dt = datetime.fromtimestamp(boundary, IST)
    slot_key = now.date().strftime("%Y%m%d") + "-" + boundary_dt.strftime("%H%M")
    already = {x.get("forecast_id") for x in forecasts}
    new_forecast = None
    if minutes >= 30 and 0 <= (minutes % 30) <= 7 and slot_key not in already and len(snapshots) >= 5:
        prior = None
        for item in reversed(snapshots[:-1]):
            age = (now - datetime.fromisoformat(item["timestamp_ist"])).total_seconds() / 60
            if 25 <= age <= 40:
                prior = item
                break
        if prior:
            spot_change = pct(spot, float(prior["spot"]))
            put_change = put_oi - float(prior.get("put_oi") or 0)
            call_change = call_oi - float(prior.get("call_oi") or 0)
            direction, score = get_direction(spot_change, put_change, call_change)
            # Build a conservative range from observed movement and a minimum volatility floor.
            recent_spots = [float(x["spot"]) for x in snapshots[-7:]]
            observed_span = max(recent_spots) - min(recent_spots) if len(recent_spots) > 1 else 0
            band = max(spot * 0.00065, observed_span * 1.35, 18.0)
            momentum_points = max(-band * 0.55, min(band * 0.55, spot - float(prior["spot"])))
            predicted = spot + (momentum_points if direction == "UP" else -abs(momentum_points) if direction == "DOWN" else 0)
            strength = min(30, abs(score) * 7)
            ce_weight = 50 + strength if direction == "UP" else 50 - strength if direction == "DOWN" else 50
            simple_reason = (
                "NIFTY का 30-मिनट momentum ऊपर है और Option Chain में Put/Call OI ने तेजी की पुष्टि की।" if direction == "UP" else
                "NIFTY का 30-मिनट momentum नीचे है और Option Chain में Call/Put OI ने कमजोरी की पुष्टि की।" if direction == "DOWN" else
                "Spot और Option Chain एक ही दिशा में साफ पुष्टि नहीं दे रहे; इसलिए अनुमान सीमित/Sideways है।"
            )
            new_forecast = {
                "forecast_id": slot_key, "forecast_time_ist": now.isoformat(),
                "target_time_ist": (now.replace(second=0, microsecond=0) + __import__("datetime").timedelta(minutes=30)).isoformat(),
                "entry_spot": spot, "predicted_spot": round(predicted, 2),
                "predicted_low": round(min(spot, predicted) - band, 2),
                "predicted_high": round(max(spot, predicted) + band, 2),
                "sideways_band_points": round(max(12.0, band * 0.45), 2),
                "predicted_direction": direction, "ce_bias_pct": ce_weight,
                "pe_bias_pct": 100 - ce_weight, "confidence_pct": 50 + strength,
                "spot_change_30m_pct": round(spot_change, 4),
                "call_oi_change": round(call_change), "put_oi_change": round(put_change),
                "pcr": round(put_oi / call_oi, 3) if call_oi else None,
                "simple_reason": simple_reason,
                "data_note": "FYERS returned option-chain strikes और NIFTY spot पर आधारित experimental model; CE/PE weight probability या trade signal नहीं है।"
            }
            forecasts.append(new_forecast)

    pending = [x for x in forecasts if x.get("forecast_id") not in evaluated_ids]
    latest_forecast = forecasts[-1] if forecasts else None
    report = {
        "status": "forecast_pending" if pending else "evaluated" if latest_eval or evaluations else "warming_up",
        "market_date": now.date().isoformat(), "generated_at_ist": now.isoformat(),
        "latest_spot": spot, "snapshots_today": len(snapshots),
        "forecast": latest_forecast, "latest_evaluation": latest_eval or (evaluations[-1] if evaluations else None),
        "pending_forecasts": len(pending), "evaluated_forecasts": len(evaluations),
        "message": "पहला 30-मिनट forecast अगली half-hour boundary पर बनेगा।" if not latest_forecast else "",
        "data_source": "FYERS"
    }
    save_private(PRIVATE_STORE, service_key, forecasts, evaluations)
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("NMG 30m forecast engine:", report["status"], "spot:", spot,
          "forecast:", (latest_forecast or {}).get("predicted_direction", "warming_up"),
          "evaluated:", len(evaluations))


if __name__ == "__main__":
    main()
