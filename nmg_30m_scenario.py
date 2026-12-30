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
from datetime import datetime, time, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from cryptography.fernet import Fernet, InvalidToken
from fyers_apiv3 import fyersModel
from nmg_telegram import send_once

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
    key = base64.urlsafe_b64encode(hashlib.sha256(service_key.encode("utf-8")).digest())
    return Fernet(key)


def load_private(service_key):
    if not PRIVATE_STORE.exists():
        return {"forecasts": [], "evaluations": [], "alerts": []}
    try:
        raw = private_cipher(service_key).decrypt(PRIVATE_STORE.read_bytes())
        data = json.loads(raw.decode("utf-8"))
        return {"forecasts": data.get("forecasts", []), "evaluations": data.get("evaluations", []), "alerts": data.get("alerts", [])}
    except (InvalidToken, ValueError, OSError) as exc:
        raise RuntimeError("Admin forecast archive decrypt नहीं हुआ; overwrite नहीं किया।") from exc


def save_private(service_key, forecasts, evaluations, alerts=None):
    raw = json.dumps({"forecasts": forecasts, "evaluations": evaluations, "alerts": alerts or []},
                     ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    PRIVATE_STORE.write_bytes(private_cipher(service_key).encrypt(raw))


def pct(new, old):
    return ((new / old) - 1.0) * 100 if old not in (None, 0) and new is not None else None


def median_change(before, after, side):
    values = []
    for symbol in set(before).intersection(after):
        a, b = before[symbol], after[symbol]
        if a.get("type") == side and a.get("ltp") is not None and b.get("ltp") is not None:
            old_value, new_value = float(a["ltp"]), float(b["ltp"])
            if old_value > 0:
                values.append((new_value / old_value - 1.0) * 100)
    if not values:
        return None
    values.sort()
    mid = len(values) // 2
    return values[mid] if len(values) % 2 else (values[mid - 1] + values[mid]) / 2


def chain_strike_summary(contracts):
    by_strike = {}
    for item in contracts.values():
        strike = item.get("strike")
        if strike is None:
            continue
        strike = float(strike)
        row = by_strike.setdefault(strike, {"ce_oi": 0.0, "pe_oi": 0.0, "ce_volume": 0.0, "pe_volume": 0.0})
        side = str(item.get("type", "")).upper()
        if side == "CE":
            row["ce_oi"] += float(item.get("oi") or 0)
            row["ce_volume"] += float(item.get("volume") or 0)
        elif side == "PE":
            row["pe_oi"] += float(item.get("oi") or 0)
            row["pe_volume"] += float(item.get("volume") or 0)
    if not by_strike:
        return {}
    strikes = sorted(by_strike)
    max_pain = min(
        strikes,
        key=lambda settle: sum(
            max(settle - strike, 0) * row["ce_oi"] + max(strike - settle, 0) * row["pe_oi"]
            for strike, row in by_strike.items()
        )
    )
    ce_oi_strike = max(strikes, key=lambda strike: by_strike[strike]["ce_oi"])
    pe_oi_strike = max(strikes, key=lambda strike: by_strike[strike]["pe_oi"])
    ce_volume_strike = max(strikes, key=lambda strike: by_strike[strike]["ce_volume"])
    pe_volume_strike = max(strikes, key=lambda strike: by_strike[strike]["pe_volume"])
    return {"max_pain_strike": max_pain, "highest_call_oi_strike": ce_oi_strike,
            "highest_put_oi_strike": pe_oi_strike, "highest_call_volume_strike": ce_volume_strike,
            "highest_put_volume_strike": pe_volume_strike}


def get_direction(spot_change, put_change_pct, call_change_pct, ce_premium_pct, pe_premium_pct):
    score, evidence = 0, []
    if spot_change is not None:
        if spot_change >= 0.06:
            score += 2; evidence.append("NIFTY momentum ऊपर")
        elif spot_change <= -0.06:
            score -= 2; evidence.append("NIFTY momentum नीचे")
    if put_change_pct is not None and call_change_pct is not None:
        if put_change_pct >= 0.25 and call_change_pct <= 0:
            score += 2; evidence.append("Put OI बढ़ा और Call OI घटा/स्थिर")
        elif call_change_pct >= 0.25 and put_change_pct <= 0:
            score -= 2; evidence.append("Call OI बढ़ा और Put OI घटा/स्थिर")
        elif put_change_pct > call_change_pct + 0.25:
            score += 1; evidence.append("Put OI की बढ़त Call से अधिक")
        elif call_change_pct > put_change_pct + 0.25:
            score -= 1; evidence.append("Call OI की बढ़त Put से अधिक")
    if ce_premium_pct is not None and pe_premium_pct is not None:
        spread = ce_premium_pct - pe_premium_pct
        if spread >= 1.0:
            score += 1; evidence.append("CE premium, PE से मजबूत")
        elif spread <= -1.0:
            score -= 1; evidence.append("PE premium, CE से मजबूत")
    # A single indicator cannot trigger a directional call; require two independent confirmations.
    confirmed = len(evidence) >= 2
    direction = "UP" if score >= 2 and confirmed else "DOWN" if score <= -2 and confirmed else "SIDEWAYS"
    return direction, score, evidence


def main():
    now = datetime.now(timezone.utc).astimezone(IST)
    if now.weekday() >= 5 or not (OPEN <= now.time() <= CLOSE):
        # Do not leave a stale warming_up label after the exchange closes.
        # Preserve any real forecast/evaluation already published for today.
        try:
            previous = json.loads(REPORT.read_text(encoding="utf-8")) if REPORT.exists() else {}
        except (OSError, ValueError):
            previous = {}
        if previous.get("market_date") != now.date().isoformat():
            previous = {}
        if not previous.get("forecast"):
            previous.update({
                "status": "market_closed",
                "market_date": now.date().isoformat(),
                "generated_at_ist": now.isoformat(),
                "message": "आज 30-मिनट forecast नहीं बन पाया; अगले NSE सत्र में FYERS snapshots फिर से जमा होंगे।",
                "data_source": "FYERS",
                "forecast": None,
                "latest_evaluation": previous.get("latest_evaluation"),
                "pending_forecasts": 0,
                "evaluated_forecasts": previous.get("evaluated_forecasts", 0)
            })
        else:
            previous["session_status"] = "market_closed"
            previous["generated_at_ist"] = now.isoformat()
        REPORT.write_text(json.dumps(previous, ensure_ascii=False, indent=2), encoding="utf-8")
        print("NSE session बंद है; report status refreshed:", now.isoformat())
        return

    base = os.environ["SUPABASE_URL"].rstrip("/")
    service_key = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
    app_id = os.environ["FYERS_APP_ID"]
    try:
        token = shared_token(base, service_key)
        client = fyersModel.FyersModel(client_id=app_id, token=token, is_async=False, log_path="")
        response = client.optionchain(data={"symbol": "NSE:NIFTY50-INDEX", "strikecount": 30, "timestamp": "", "greeks": "1"})
        if not isinstance(response, dict) or response.get("s") != "ok":
            raise RuntimeError("FYERS Option Chain response valid नहीं है: " + str(response)[:350])
    except Exception as exc:
        detail = str(exc)[:350]
        expired = "valid token" in detail.lower() or "code': -15" in detail.lower() or 'code": -15' in detail.lower()
        status = "needs_fyers_reconnect" if expired else "fyers_unavailable"
        report = {
            "status": status, "market_date": now.date().isoformat(),
            "generated_at_ist": now.isoformat(), "data_source": "FYERS",
            "snapshots_today": len([x for x in read_jsonl(SNAPSHOTS) if x.get("market_date") == now.date().isoformat()]),
            "message": "Admin को NMG ऐप में Connect / Reconnect FYERS करके नया shared token save करना होगा।" if expired else "FYERS से अभी valid Option Chain नहीं मिली; कुछ देर बाद फिर कोशिश होगी।",
            "provider_detail": detail
        }
        REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print("NMG 30m forecast engine safely skipped:", status, detail)
        return
    data = response.get("data") or {}
    rows = data.get("optionsChain") or []
    spot = float(data.get("underlyingValue") or data.get("underlying_value") or 0)
    call_oi = float(data.get("callOi") or data.get("call_oi") or 0)
    put_oi = float(data.get("putOi") or data.get("put_oi") or 0)
    # Some FYERS responses carry the underlying quote as a separate chain row.
    if spot <= 0:
        for quote in rows:
            quote_kind = str(quote.get("option_type") or quote.get("optionType") or "").upper().strip()
            quote_ltp = quote.get("ltp", quote.get("last_price"))
            if quote_kind in ("", "XX", "INDEX") and quote_ltp is not None:
                try:
                    spot = float(quote_ltp)
                    break
                except (TypeError, ValueError):
                    pass
    contracts = {}
    for index, row in enumerate(rows):
        # Some FYERS option-chain responses omit a trading symbol. Do not drop
        # otherwise valid CE/PE contracts solely for that optional field.
        kind = str(row.get("option_type") or row.get("optionType") or row.get("type") or "").upper().strip()
        if kind in ("CALL", "C"):
            kind = "CE"
        elif kind in ("PUT", "P"):
            kind = "PE"
        if kind not in ("CE", "PE"):
            descriptor = " ".join(str(row.get(k) or "") for k in ("symbol", "tradingsymbol", "ex_symbol", "description")).upper()
            if descriptor.endswith("CE") or " CALL " in f" {descriptor} ":
                kind = "CE"
            elif descriptor.endswith("PE") or " PUT " in f" {descriptor} ":
                kind = "PE"
        strike_value = row.get("strike_price", row.get("strikePrice", row.get("strike")))
        ltp_value = row.get("ltp", row.get("last_price"))
        symbol = str(row.get("symbol") or row.get("tradingsymbol") or row.get("fyToken") or "").strip()
        if kind in ("CE", "PE") and strike_value is not None and ltp_value is not None:
            if not symbol:
                symbol = f"{float(strike_value):g}-{kind}-{index}"
            contracts[symbol] = {"type": kind, "strike": float(strike_value),
                                 "ltp": float(ltp_value), "oi": float(row.get("oi") or 0),
                                 "volume": float(row.get("volume") or 0),
                                 "change_oi": float(row.get("oich", row.get("change_oi")) or 0),
                                 "bid": float(row.get("bid", row.get("bid_price")) or 0),
                                 "ask": float(row.get("ask", row.get("ask_price")) or 0),
                                 "iv": float(row.get("iv") or 0)}
    if spot <= 0 or not contracts:
        sample_keys = sorted({str(k) for row in rows[:3] for k in row.keys()}) if rows else []
        raise RuntimeError("FYERS से NIFTY spot या option contracts नहीं मिले। rows=" + str(len(rows)) + ", sample_fields=" + ",".join(sample_keys))

    ce_volume = sum(x["volume"] for x in contracts.values() if x["type"] == "CE")
    pe_volume = sum(x["volume"] for x in contracts.values() if x["type"] == "PE")
    strike_summary = chain_strike_summary(contracts)
    snapshot = {"timestamp_ist": now.isoformat(), "market_date": now.date().isoformat(),
                "spot": spot, "call_oi": call_oi, "put_oi": put_oi,
                "ce_volume": ce_volume, "pe_volume": pe_volume,
                "total_volume": ce_volume + pe_volume, **strike_summary, "contracts": contracts}
    append_jsonl(SNAPSHOTS, snapshot)
    snapshots = [x for x in read_jsonl(SNAPSHOTS) if x.get("market_date") == now.date().isoformat()]
    snapshots = snapshots[-180:]

    private_data = load_private(service_key)
    forecasts = private_data["forecasts"]
    evaluations = private_data["evaluations"]
    evaluated_ids = {x.get("forecast_id") for x in evaluations}
    latest_eval = None

    # Evaluate prior forecasts once the full 30-minute horizon has elapsed. Use the first verified FYERS snapshot at/after target.
    for forecast in forecasts:
        fid = forecast.get("forecast_id")
        if fid in evaluated_ids:
            continue
        try:
            target = datetime.fromisoformat(forecast["target_time_ist"])
            age = (now - target).total_seconds() / 60
            if age < 0:
                continue
            if age > 60:
                missed = {
                    "forecast_id": fid, "forecast_time_ist": forecast.get("forecast_time_ist"),
                    "evaluated_at_ist": now.isoformat(), "entry_spot": forecast.get("entry_spot"),
                    "predicted_direction": forecast.get("predicted_direction"),
                    "direction_hit": None, "range_hit": None, "status": "missed_data_window",
                    "evaluation_note": "Target window के बाद 60 मिनट तक सत्यापित FYERS spot नहीं मिला; accuracy में शामिल नहीं।"
                }
                evaluations.append(missed)
                evaluated_ids.add(fid)
                latest_eval = missed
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
                "evaluated_at_ist": now.isoformat(), "actual_time_ist": actual["timestamp_ist"], "status": "scored",
                "entry_spot": forecast["entry_spot"], "actual_spot": actual_spot,
                "actual_change_points": round(change, 2), "actual_direction": actual_dir,
                "predicted_direction": predicted_dir, "direction_hit": bool(hit),
                "range_hit": bool(low <= actual_spot <= high),
                "absolute_error_points": round(abs(actual_spot - float(forecast["predicted_spot"])), 2),
                "actual_call_oi": actual.get("call_oi"), "actual_put_oi": actual.get("put_oi"),
                "actual_call_oi_change": round(float(actual.get("call_oi") or 0) - float(forecast.get("call_oi") or 0)),
                "actual_put_oi_change": round(float(actual.get("put_oi") or 0) - float(forecast.get("put_oi") or 0)),
                "actual_pcr": round(float(actual.get("put_oi") or 0) / float(actual.get("call_oi") or 1), 3) if float(actual.get("call_oi") or 0) > 0 else None,
                "evaluation_note": ("अनुमान की दिशा सही रही: 30 मिनट बाद NIFTY अनुमानित दिशा में चला।" if hit else "अनुमान गलत रहा: 30 मिनट बाद NIFTY अनुमानित दिशा के उलट चला।"),
            }
            evaluations.append(evaluation)
            evaluated_ids.add(fid)
            latest_eval = evaluation
        except (KeyError, ValueError, TypeError):
            continue

    # GitHub scheduled jobs are best-effort and can be delayed or skipped.
    # Do not require a narrow half-hour clock window: create a forecast whenever
    # a fresh FYERS snapshot can be compared with a 20–90 minute prior snapshot.
    # One open forecast at a time prevents overlapping 30-minute evaluations.
    minutes = int((now - now.replace(hour=9, minute=15, second=0, microsecond=0)).total_seconds() / 60)
    slot = minutes // 30
    slot_start = now.replace(hour=9, minute=15, second=0, microsecond=0)
    boundary = slot_start.timestamp() + slot * 30 * 60
    boundary_dt = datetime.fromtimestamp(boundary, IST)
    slot_key = now.date().strftime("%Y%m%d") + "-" + boundary_dt.strftime("%H%M")
    already = {x.get("forecast_id") for x in forecasts}
    new_forecast = None
    has_open_forecast = any(x.get("forecast_id") not in evaluated_ids for x in forecasts)
    if now.time() <= time(15, 0) and minutes >= 20 and slot_key not in already and not has_open_forecast and len(snapshots) >= 2:
        prior = None
        for item in reversed(snapshots[:-1]):
            age = (now - datetime.fromisoformat(item["timestamp_ist"])).total_seconds() / 60
            if 20 <= age <= 90:
                prior = item
                break
        if prior:
            spot_change = pct(spot, float(prior["spot"]))
            put_change = put_oi - float(prior.get("put_oi") or 0)
            call_change = call_oi - float(prior.get("call_oi") or 0)
            put_change_pct = pct(put_oi, float(prior.get("put_oi") or 0))
            call_change_pct = pct(call_oi, float(prior.get("call_oi") or 0))
            ce_premium_pct = median_change(prior.get("contracts", {}), contracts, "CE")
            pe_premium_pct = median_change(prior.get("contracts", {}), contracts, "PE")
            direction, score, evidence = get_direction(spot_change, put_change_pct, call_change_pct, ce_premium_pct, pe_premium_pct)
            # Build a conservative range from observed movement and a minimum volatility floor.
            recent_spots = [float(x["spot"]) for x in snapshots[-7:]]
            observed_span = max(recent_spots) - min(recent_spots) if len(recent_spots) > 1 else 0
            band = max(spot * 0.00065, observed_span * 1.35, 18.0)
            momentum_points = max(-band * 0.55, min(band * 0.55, spot - float(prior["spot"])))
            predicted = spot + (momentum_points if direction == "UP" else -abs(momentum_points) if direction == "DOWN" else 0)
            strength = min(24, abs(score) * 5)
            ce_weight = (50 + strength) if direction == "UP" else (50 - strength) if direction == "DOWN" else None
            confidence = min(78, 45 + abs(score) * 7) if direction != "SIDEWAYS" else None
            simple_reason = (
                "NIFTY momentum ऊपर था और कम-से-कम एक option-chain संकेत ने तेजी की तरफ समर्थन दिया।" if direction == "UP" else
                "NIFTY momentum नीचे था और कम-से-कम एक option-chain संकेत ने कमजोरी की तरफ समर्थन दिया।" if direction == "DOWN" else
                "Spot और Option Chain में एक जैसी दिशा की कम-से-कम दो स्वतंत्र पुष्टियाँ नहीं मिलीं; इसलिए Sideways/अनिश्चित रखा गया।"
            )
            evidence_lines = []
            evidence_lines.append(f"Spot: {spot_change:+.3f}% (लगभग {spot - float(prior['spot']):+.2f} अंक)" if spot_change is not None else "Spot बदलाव: उपलब्ध नहीं")
            evidence_lines.append(f"Put OI: {put_change:+,.0f} ({put_change_pct:+.3f}%)" if put_change_pct is not None else f"Put OI बदलाव: {put_change:+,.0f} (प्रतिशत उपलब्ध नहीं)")
            evidence_lines.append(f"Call OI: {call_change:+,.0f} ({call_change_pct:+.3f}%)" if call_change_pct is not None else f"Call OI बदलाव: {call_change:+,.0f} (प्रतिशत उपलब्ध नहीं)")
            evidence_lines.append(f"CE median premium: {ce_premium_pct:+.2f}%" if ce_premium_pct is not None else "CE premium तुलना: उपलब्ध नहीं")
            evidence_lines.append(f"PE median premium: {pe_premium_pct:+.2f}%" if pe_premium_pct is not None else "PE premium तुलना: उपलब्ध नहीं")
            new_forecast = {
                "forecast_id": slot_key, "forecast_time_ist": now.isoformat(),
                "target_time_ist": (now.replace(second=0, microsecond=0) + __import__("datetime").timedelta(minutes=30)).isoformat(),
                "entry_spot": spot, "predicted_spot": round(predicted, 2),
                "predicted_low": round(min(spot, predicted) - band, 2),
                "predicted_high": round(max(spot, predicted) + band, 2),
                "sideways_band_points": round(max(12.0, band * 0.45), 2),
                "predicted_direction": direction, "score": score, "ce_bias_pct": ce_weight,
                "pe_bias_pct": (100 - ce_weight) if ce_weight is not None else None,
                "confidence_pct": confidence,
                "spot_change_30m_pct": round(spot_change, 4) if spot_change is not None else None,
                "call_oi": round(call_oi), "put_oi": round(put_oi),
                "call_oi_change": round(call_change), "put_oi_change": round(put_change),
                "call_oi_change_pct": round(call_change_pct, 3) if call_change_pct is not None else None,
                "put_oi_change_pct": round(put_change_pct, 3) if put_change_pct is not None else None,
                "pcr": round(put_oi / call_oi, 3) if call_oi else None,
                "ce_volume": round(ce_volume), "pe_volume": round(pe_volume),
                "total_volume": round(ce_volume + pe_volume),
                **strike_summary,
                "ce_premium_median_change_pct": round(ce_premium_pct, 3) if ce_premium_pct is not None else None,
                "pe_premium_median_change_pct": round(pe_premium_pct, 3) if pe_premium_pct is not None else None,
                "evidence": evidence, "evidence_detail": evidence_lines, "simple_reason": simple_reason + (" संकेत: " + "; ".join(evidence) if evidence else " निर्णायक पुष्टि नहीं मिली।"),
                "data_note": "FYERS returned option-chain strikes और NIFTY spot पर आधारित experimental model; CE/PE weight probability या trade signal नहीं है।"
            }
            forecasts.append(new_forecast)

    today_forecasts = [x for x in forecasts
                       if str(x.get("forecast_time_ist", "")).startswith(now.date().isoformat())]
    today_ids = {x.get("forecast_id") for x in today_forecasts}
    today_evaluations = [x for x in evaluations if x.get("forecast_id") in today_ids]
    pending = [x for x in today_forecasts if x.get("forecast_id") not in evaluated_ids]
    latest_forecast = today_forecasts[-1] if today_forecasts else None
    latest_today_eval = latest_eval or (today_evaluations[-1] if today_evaluations else None)
    report = {
        "status": "forecast_pending" if pending else "evaluated" if latest_forecast and latest_today_eval else "warming_up",
        "market_date": now.date().isoformat(), "generated_at_ist": now.isoformat(),
        "latest_spot": spot, "snapshots_today": len(snapshots),
        "forecast": latest_forecast, "latest_evaluation": latest_today_eval,
        "pending_forecasts": len(pending), "evaluated_forecasts": len(today_evaluations),
        "message": "आज का पहला 30-मिनट forecast अगली half-hour boundary पर बनेगा।" if not latest_forecast else "",
        "data_source": "FYERS"
    }
    save_private(service_key, forecasts, evaluations)
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("NMG 30m forecast engine:", report["status"], "spot:", spot,
          "forecast:", (latest_forecast or {}).get("predicted_direction", "warming_up"),
          "evaluated:", len(evaluations))

    if new_forecast:
        direction_hi = {"UP": "तेजी", "DOWN": "गिरावट", "SIDEWAYS": "साइडवेज"}.get(
            new_forecast.get("predicted_direction"), "अनिश्चित"
        )
        ce_weight_text = (f"{new_forecast['ce_bias_pct']}%" if new_forecast.get("ce_bias_pct") is not None else "लागू नहीं (Sideways)")
        pe_weight_text = (f"{new_forecast['pe_bias_pct']}%" if new_forecast.get("pe_bias_pct") is not None else "लागू नहीं (Sideways)")
        pcr_text = f"{new_forecast['pcr']:.3f}" if new_forecast.get("pcr") is not None else "उपलब्ध नहीं"
        send_once(
            "forecast:" + str(new_forecast["forecast_id"]),
            "📊 NMG 30-मिनट NIFTY रिपोर्ट\n"
            f"समय: {new_forecast.get('forecast_time_ist')} | अगली जाँच: {new_forecast.get('target_time_ist')}\n"
            f"NIFTY अभी: {float(new_forecast.get('entry_spot') or 0):,.2f}\n"
            f"रुझान: {direction_hi} | मॉडल स्कोर: {new_forecast.get('score', 'N/A')}\n"
            f"CE/PE झुकाव: CE {ce_weight_text} | PE {pe_weight_text}\n"
            f"संभावित रेंज: {float(new_forecast.get('predicted_low') or 0):,.2f}–"
            f"{float(new_forecast.get('predicted_high') or 0):,.2f}\n"
            f"PCR: {pcr_text} | Call OI: {new_forecast.get('call_oi', 'N/A')} | Put OI: {new_forecast.get('put_oi', 'N/A')}\n"
            f"पिछली तुलना: Spot {new_forecast.get('spot_change_30m_pct', 'N/A')}% | "
            f"Call OI {new_forecast.get('call_oi_change_pct', 'N/A')}% | Put OI {new_forecast.get('put_oi_change_pct', 'N/A')}%\n"
            f"Premium median: CE {new_forecast.get('ce_premium_median_change_pct', 'N/A')}% | "
            f"PE {new_forecast.get('pe_premium_median_change_pct', 'N/A')}%\n"
            f"क्यों यह रुझान: {new_forecast.get('simple_reason', '')}\n"
            "डेटा के संकेत:\n- " + "\n- ".join(new_forecast.get("evidence_detail", [])) + "\n"
            "नोट: यह शोध-आधारित अनुमान है, गारंटी या buy/sell call नहीं। CE/PE झुकाव जीतने की probability नहीं है।"
        )

    elif pending and latest_forecast:
        # A forecast created before a code update may still be pending. Re-send
        # that existing forecast once in the clearer format; do not wait for a
        # new half-hour slot and do not create a duplicate forecast.
        direction_hi = {"UP": "तेजी", "DOWN": "गिरावट", "SIDEWAYS": "साइडवेज"}.get(
            latest_forecast.get("predicted_direction"), "अनिश्चित"
        )
        ce_value = latest_forecast.get("ce_bias_pct")
        pe_value = latest_forecast.get("pe_bias_pct")
        ce_weight_text = f"{ce_value}%" if ce_value is not None else "लागू नहीं (Sideways/अनिश्चित)"
        pe_weight_text = f"{pe_value}%" if pe_value is not None else "लागू नहीं (Sideways/अनिश्चित)"
        pcr_value = latest_forecast.get("pcr")
        pcr_text = f"{float(pcr_value):.3f}" if pcr_value is not None else "उपलब्ध नहीं"
        evidence_lines = [
            f"Spot का पिछला बदलाव: {latest_forecast.get('spot_change_30m_pct', 'उपलब्ध नहीं')}%",
            f"Call OI बदलाव: {latest_forecast.get('call_oi_change', 'उपलब्ध नहीं')} ({latest_forecast.get('call_oi_change_pct', 'N/A')}%)",
            f"Put OI बदलाव: {latest_forecast.get('put_oi_change', 'उपलब्ध नहीं')} ({latest_forecast.get('put_oi_change_pct', 'N/A')}%)",
            f"CE premium median बदलाव: {latest_forecast.get('ce_premium_median_change_pct', 'N/A')}%",
            f"PE premium median बदलाव: {latest_forecast.get('pe_premium_median_change_pct', 'N/A')}%",
        ]
        send_once(
            "forecast-explained:" + str(latest_forecast.get("forecast_id")),
            "📊 NMG 30-मिनट NIFTY रिपोर्ट (अपडेटेड फॉर्मेट)\\n"
            f"समय: {latest_forecast.get('forecast_time_ist')} | अगली जाँच: {latest_forecast.get('target_time_ist')}\\n"
            f"NIFTY शुरुआत: {float(latest_forecast.get('entry_spot') or 0):,.2f}\\n"
            f"अनुमानित दिशा: {direction_hi} | मॉडल स्कोर: {latest_forecast.get('score', 'पुराने अनुमान में उपलब्ध नहीं')}\\n"
            f"CE झुकाव: {ce_weight_text} | PE झुकाव: {pe_weight_text}\\n"
            f"संभावित रेंज: {float(latest_forecast.get('predicted_low') or 0):,.2f}–{float(latest_forecast.get('predicted_high') or 0):,.2f}\\n"
            f"PCR: {pcr_text} | Call OI: {latest_forecast.get('call_oi', 'N/A')} | Put OI: {latest_forecast.get('put_oi', 'N/A')}\\n"
            f"कारण: {latest_forecast.get('simple_reason', 'यह पुराना pending forecast है; मूल विस्तृत कारण उपलब्ध नहीं।')}\\n"
            "डेटा के संकेत:\\n- " + "\\n- ".join(evidence_lines) + "\\n"
            "स्थिति: 30-मिनट परिणाम की जाँच बाकी है।\\n"
            "नोट: यह शोध-आधारित अनुमान है, गारंटी या buy/sell call नहीं।"
        )

    if latest_eval:
        eval_id = str(latest_eval.get("forecast_id") or "unknown")
        if latest_eval.get("status") == "scored":
            result_text = "सही" if latest_eval.get("direction_hit") else "गलत"
            pred_hi = {"UP": "तेजी", "DOWN": "गिरावट", "SIDEWAYS": "साइडवेज"}.get(latest_eval.get("predicted_direction"), "अनिश्चित")
            actual_hi = {"UP": "तेजी", "DOWN": "गिरावट", "SIDEWAYS": "साइडवेज"}.get(latest_eval.get("actual_direction"), "अनिश्चित")
            range_text = "रेंज के अंदर" if latest_eval.get("range_hit") else "रेंज के बाहर"
            call_delta = latest_eval.get("actual_call_oi_change")
            put_delta = latest_eval.get("actual_put_oi_change")
            oi_explain = (f"अगली जाँच तक Call OI {float(call_delta):+,.0f} और Put OI {float(put_delta):+,.0f} बदला।" if call_delta is not None and put_delta is not None else "अगली जाँच के OI बदलाव उपलब्ध नहीं; कारण की पुष्टि सीमित है।")
            verdict_reason = (f"सही क्यों: अनुमान {pred_hi} था और वास्तविक चाल भी {actual_hi} रही।" if latest_eval.get("direction_hit") else f"गलत क्यों: अनुमान {pred_hi} था, लेकिन वास्तविक चाल {actual_hi} रही।")
            send_once(
                "forecast-evaluation:" + eval_id,
                "🧾 NMG 30-मिनट अनुमान की जाँच\n"
                f"नतीजा: {result_text}\n"
                f"अनुमान: {pred_hi} | वास्तविक: {actual_hi}\n"
                f"शुरुआती NIFTY: {float(latest_eval.get('entry_spot') or 0):,.2f} | "
                f"30 मिनट बाद: {float(latest_eval.get('actual_spot') or 0):,.2f}\n"
                f"वास्तविक बदलाव: {float(latest_eval.get('actual_change_points') or 0):+.2f} अंक\n"
                f"रेंज जाँच: {range_text}\n"
                f"क्यों: {verdict_reason}\n{oi_explain}\n"
                "ध्यान दें: OI बदलाव सहायक संदर्भ है, अकेले कारण/दिशा का प्रमाण नहीं। यह एक forecast का नतीजा है, कुल accuracy नहीं।"
            )
        else:
            send_once(
                "forecast-evaluation:" + eval_id,
                "⚠️ NMG forecast evaluation: इस अवधि के लिए सत्यापित FYERS spot data नहीं मिला। "
                "इस forecast को accuracy score में शामिल नहीं किया गया।"
            )


if __name__ == "__main__":
    main()
