"""Automatic 30-minute NIFTY + option-chain scenario builder.

Runs from GitHub Actions every five minutes during NSE hours. It persists real FYERS
snapshots in reports/history and publishes a simple Hindi scenario for the app.
No user prompt, Streamlit session, or Gemini quota is required.
"""
import json
import os
import urllib.parse
import urllib.request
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
REPORT = OUT / "nifty-30m-scenario.json"
MARKET_OPEN = time(9, 15)
MARKET_CLOSE = time(15, 30)


def rest(url, key):
    req = urllib.request.Request(url, headers={
        "apikey": key, "Authorization": "Bearer " + key,
        "Content-Type": "application/json"
    })
    with urllib.request.urlopen(req, timeout=25) as response:
        raw = response.read().decode()
        return json.loads(raw) if raw else []


def get_shared_token(base, key):
    for page in range(1, 51):
        data = rest(base + f"/auth/v1/admin/users?page={page}&per_page=100", key)
        users = data.get("users", []) if isinstance(data, dict) else []
        for user in users:
            token = ((user.get("app_metadata") or {}).get("nmg_fyers_access_token"))
            if token:
                return token
        if len(users) < 100:
            break
    raise RuntimeError("Shared FYERS token missing. Admin must reconnect FYERS in NMG.")


def append_snapshot(snapshot):
    with SNAPSHOTS.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(snapshot, ensure_ascii=False) + "\n")


def read_snapshots():
    rows = []
    if SNAPSHOTS.exists():
        for line in SNAPSHOTS.read_text(encoding="utf-8").splitlines():
            try:
                item = json.loads(line)
                if item.get("market_date") == datetime.now(IST).date().isoformat():
                    rows.append(item)
            except Exception:
                pass
    return rows[-150:]


def pct(new, old):
    return (new / old - 1) * 100 if old not in (None, 0) and new is not None else None


def build_report(old, current, now):
    contracts_old = old.get("contracts", {})
    contracts_now = current.get("contracts", {})
    common = []
    for symbol in set(contracts_old) & set(contracts_now):
        a, b = contracts_old[symbol], contracts_now[symbol]
        if a.get("ltp") and b.get("ltp"):
            common.append({"type": b.get("type"), "change_pct": pct(b["ltp"], a["ltp"]),
                           "strike": b.get("strike"), "symbol": symbol})
    ce = [x["change_pct"] for x in common if x["type"] == "CE" and x["change_pct"] is not None]
    pe = [x["change_pct"] for x in common if x["type"] == "PE" and x["change_pct"] is not None]
    spot_move = pct(current.get("spot"), old.get("spot"))
    put_change = current["put_oi"] - old["put_oi"] if old.get("put_oi") is not None else None
    call_change = current["call_oi"] - old["call_oi"] if old.get("call_oi") is not None else None
    put_pct = pct(current["put_oi"], old.get("put_oi"))
    call_pct = pct(current["call_oi"], old.get("call_oi"))
    pcr = current["put_oi"] / current["call_oi"] if current.get("call_oi") else None
    pcr_old = old["put_oi"] / old["call_oi"] if old.get("call_oi") else None
    pcr_delta = pct(pcr, pcr_old)
    bullish = spot_move is not None and spot_move > 0.08 and put_change is not None and put_change > 0 and (call_change is None or call_change <= 0)
    bearish = spot_move is not None and spot_move < -0.08 and call_change is not None and call_change > 0 and (put_change is None or put_change <= 0)
    if bullish:
        bias, reason = "तेजी का झुकाव", "NIFTY ऊपर है और Put OI में बढ़ोतरी दिखी; यह संभावित support का संकेत है।"
    elif bearish:
        bias, reason = "मंदी का झुकाव", "NIFTY नीचे है और Call OI में बढ़ोतरी दिखी; यह संभावित resistance का संकेत है।"
    else:
        bias, reason = "मिला-जुला / WAIT", "Spot और OI में साफ एक-दिशा confirmation नहीं है; अभी WAIT बेहतर research stance है।"
    top_ce = sorted([x for x in common if x["type"] == "CE" and x["change_pct"] is not None], key=lambda x: x["change_pct"], reverse=True)[:5]
    top_pe = sorted([x for x in common if x["type"] == "PE" and x["change_pct"] is not None], key=lambda x: x["change_pct"], reverse=True)[:5]
    return {
        "status": "complete", "market_date": now.date().isoformat(),
        "generated_at_ist": now.isoformat(), "window_start_ist": old["timestamp_ist"],
        "window_end_ist": current["timestamp_ist"], "window_minutes": round((datetime.fromisoformat(current["timestamp_ist"]) - datetime.fromisoformat(old["timestamp_ist"])).total_seconds()/60, 1),
        "spot_start": old.get("spot"), "spot_now": current.get("spot"), "spot_change_pct": spot_move,
        "call_oi_start": old.get("call_oi"), "call_oi_now": current.get("call_oi"), "call_oi_change": call_change, "call_oi_change_pct": call_pct,
        "put_oi_start": old.get("put_oi"), "put_oi_now": current.get("put_oi"), "put_oi_change": put_change, "put_oi_change_pct": put_pct,
        "pcr_start": pcr_old, "pcr_now": pcr, "pcr_change_pct": pcr_delta,
        "ce_premium_median_change_pct": sorted(ce)[len(ce)//2] if ce else None,
        "pe_premium_median_change_pct": sorted(pe)[len(pe)//2] if pe else None,
        "common_contracts": len(common), "top_ce_premium_movers": top_ce, "top_pe_premium_movers": top_pe,
        "bias": bias, "reason": reason,
        "next_30m_scenario": ("तेजी बनी रह सकती है, लेकिन spot ऊपर टिके और Put OI support कायम रहे तभी; spot/OI पलटे तो bias रद्द।" if bullish else
                             "दबाव बना रह सकता है, लेकिन spot नीचे टिके और Call OI resistance कायम रहे तभी; spot/OI पलटे तो bias रद्द।" if bearish else
                             "Sideways या तेज उतार-चढ़ाव संभव; साफ spot + OI confirmation आने तक CE/PE chase न करें।"),
        "data_note": "FYERS option-chain API के returned strikes पर आधारित; full-market OI नहीं। Premium comparison केवल समान contracts का। यह conditional research scenario है, guaranteed forecast नहीं।"
    }


def main():
    now = datetime.now(timezone.utc).astimezone(IST)
    if now.weekday() >= 5 or not (MARKET_OPEN <= now.time() <= MARKET_CLOSE):
        print("Outside NSE session; no snapshot:", now.isoformat())
        return
    base = os.environ["SUPABASE_URL"].rstrip("/")
    key = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
    app_id = os.environ["FYERS_APP_ID"]
    token = get_shared_token(base, key)
    client = fyersModel.FyersModel(client_id=app_id, token=token, is_async=False, log_path="")
    response = client.optionchain(data={"symbol":"NSE:NIFTY50-INDEX","strikecount":30,"timestamp":"","greeks":"1"})
    if not isinstance(response, dict) or response.get("s") != "ok":
        raise RuntimeError("FYERS optionchain failed: " + str(response)[:400])
    data = response.get("data") or {}
    rows = data.get("optionsChain") or []
    if not rows:
        raise RuntimeError("FYERS returned no option-chain rows.")
    spot = float(data.get("underlyingValue") or 0)
    call_oi = float(data.get("callOi") or 0)
    put_oi = float(data.get("putOi") or 0)
    contracts = {}
    for row in rows:
        typ = str(row.get("option_type") or "").upper()
        symbol = str(row.get("symbol") or "")
        if typ in ("CE", "PE") and symbol and row.get("ltp") is not None:
            contracts[symbol] = {"type":typ, "strike":row.get("strike_price"),
                                 "ltp":float(row["ltp"]), "oi":row.get("oi")}
    if spot <= 0 or not contracts:
        raise RuntimeError("FYERS response missing NIFTY spot or option contracts.")
    snapshot = {"timestamp_ist":now.isoformat(),"market_date":now.date().isoformat(),
                "spot":spot,"call_oi":call_oi,"put_oi":put_oi,"contracts":contracts}
    append_snapshot(snapshot)
    history = read_snapshots()
    # Pick the nearest snapshot at least 29 minutes old, to tolerate 5-minute scheduler jitter.
    candidates = []
    for item in history[:-1]:
        try:
            age = (now - datetime.fromisoformat(item["timestamp_ist"])).total_seconds()/60
            if 29 <= age <= 42:
                candidates.append((abs(age-30), item))
        except Exception:
            continue
    if not candidates:
        report = {"status":"warming_up","market_date":now.date().isoformat(),
                  "generated_at_ist":now.isoformat(),"message":"30-minute window बन रही है। 30 मिनट के पुराने और नए FYERS snapshots मिलने पर report अपने-आप बनेगी।",
                  "snapshots_today":len(history),"latest_spot":spot,"data_source":"FYERS"}
    else:
        old = sorted(candidates,key=lambda x:x[0])[0][1]
        report = build_report(old,snapshot,now)
        report["snapshots_today"] = len(history)
        report["data_source"] = "FYERS"
    REPORT.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print("NMG 30m scenario:",report["status"],"snapshots:",len(history),"spot:",spot,"bias:",report.get("bias","warming_up"))


if __name__ == "__main__":
    main()
