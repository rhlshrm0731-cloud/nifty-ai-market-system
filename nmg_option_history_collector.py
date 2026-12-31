import os, json, urllib.request, urllib.parse, urllib.error
from datetime import datetime, timedelta, time, timezone
from zoneinfo import ZoneInfo
from fyers_apiv3 import fyersModel

IST = ZoneInfo("Asia/Kolkata")
BASE = os.environ["SUPABASE_URL"].rstrip("/")
KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
APP_ID = os.environ["FYERS_APP_ID"]
ADMIN = os.environ.get("NMG_ADMIN_EMAIL", "rsgour2323@gmail.com").lower()
KEEP_DAYS = 45  # calendar window covering roughly 30 NSE trading sessions
STRIKE_BAND = 300
MAX_CONTRACTS = 24

def rest(path, method="GET", payload=None, prefer="return=representation"):
    body = json.dumps(payload, default=str).encode() if payload is not None else None
    req = urllib.request.Request(BASE + path, data=body, method=method, headers={
        "apikey": KEY, "Authorization": "Bearer " + KEY,
        "Content-Type": "application/json", "Prefer": prefer
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read().decode()
            return json.loads(raw) if raw else []
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")[:1200]
        raise RuntimeError(f"Supabase REST {method} {path.split('?')[0]} failed: HTTP {exc.code}: {detail}") from exc

def token_from_admin():
    # The OAuth token is stored in the admin user's app_metadata. Do not bind
    # collectors to a hard-coded email: account email changes and users beyond
    # the first 100 must not silently break scheduled collection.
    for page in range(1, 51):
        result = rest(f"/auth/v1/admin/users?page={page}&per_page=100")
        users = result.get("users", []) if isinstance(result, dict) else []
        for user in users:
            token = ((user.get("app_metadata") or {}).get("nmg_fyers_access_token"))
            if token:
                return token
        if len(users) < 100:
            break
    raise RuntimeError("Shared FYERS token missing; Admin must connect/reconnect FYERS in NMG.")

def run():
    now = datetime.now(IST)
    backfill = os.environ.get("NMG_BACKFILL") == "1"

    # Scheduled incremental collection remains restricted to live NSE hours.
    # An explicitly requested manual backfill may run outside market hours:
    # FYERS historical candles are fetched for the date range, while the
    # option-chain response is used only to discover currently available symbols.
    if not backfill and (now.weekday() >= 5 or not (time(9, 15) <= now.time() <= time(15, 30))):
        print("Outside NSE session; scheduled collection skipped. Set NMG_BACKFILL=1 for a manual historical backfill.")
        return

    mode = "MANUAL_BACKFILL" if backfill else "INTRADAY_INCREMENTAL"
    print("Starting NMG candle collector", mode, now.isoformat())
    try:
        token = token_from_admin()
        client = fyersModel.FyersModel(client_id=APP_ID, token=token, is_async=False, log_path="")
        chain_resp = client.optionchain(data={"symbol":"NSE:NIFTY50-INDEX","strikecount":20,"timestamp":"","greeks":"1"})
        if not isinstance(chain_resp, dict) or chain_resp.get("s") != "ok":
            detail = str(chain_resp)[:300]
            if "valid token" in detail.lower() or "'code': -15" in detail or '"code": -15' in detail:
                print("FYERS shared token expired or invalid. Admin must Connect / Reconnect FYERS in NMG; option-history collection safely skipped.")
                return
            raise RuntimeError("Option chain unavailable: " + detail)
    except Exception as exc:
        detail = str(exc)[:300]
        if "valid token" in detail.lower() or "code': -15" in detail.lower() or 'code": -15' in detail.lower():
            print("FYERS shared token expired or invalid. Admin must Connect / Reconnect FYERS in NMG; option-history collection safely skipped.")
            return
        raise
    data = chain_resp.get("data") or {}
    rows = data.get("optionsChain") or []
    spot_row = next((x for x in rows if str(x.get("option_type") or "").upper() in ("", "XX", "INDEX")), None)
    spot = float(data.get("underlyingValue") or data.get("underlying_value") or (spot_row or {}).get("ltp") or (spot_row or {}).get("last_price") or 0)
    if spot <= 0:
        raise RuntimeError("NIFTY spot missing in option chain.")
    contracts = []
    for row in rows:
        side = str(row.get("option_type") or "").upper()
        symbol = str(row.get("symbol") or "")
        strike = float(row.get("strike_price") or row.get("strike") or 0)
        if side in ("CE","PE") and symbol and strike and abs(strike-spot) <= STRIKE_BAND:
            contracts.append((abs(strike-spot), symbol, side, strike, str(row.get("expiry") or "")))
    # Keep the same number of CE and PE contracts nearest to ATM; sorting the
    # combined list can otherwise select a lopsided side when strikes tie.
    per_side = MAX_CONTRACTS // 2
    ce_contracts = sorted((x for x in contracts if x[2] == "CE"), key=lambda x: (x[0], x[1]))[:per_side]
    pe_contracts = sorted((x for x in contracts if x[2] == "PE"), key=lambda x: (x[0], x[1]))[:per_side]
    contracts = ce_contracts + pe_contracts
    if not contracts:
        raise RuntimeError("No eligible NIFTY option symbols found.")
    start = (now.date() - timedelta(days=KEEP_DAYS)).isoformat() if backfill else now.date().isoformat()
    end = now.date().isoformat()
    saved = 0
    for _, symbol, side, strike, expiry in contracts:
        response = client.history(data={
            "symbol": symbol, "resolution": "1", "date_format": "1",
            "range_from": start, "range_to": end, "cont_flag": "0", "oi_flag": "1"
        })
        if not isinstance(response, dict) or response.get("s") != "ok":
            print("History skipped", symbol, str(response)[:160])
            continue
        candles = response.get("candles") or []
        batch = []
        for candle in candles:
            if len(candle) < 6:
                continue
            stamp = datetime.fromtimestamp(int(candle[0]), timezone.utc).isoformat()
            batch.append({
                "symbol": symbol, "candle_at": stamp, "option_type": side,
                "strike": strike, "expiry": expiry,
                "open": candle[1], "high": candle[2], "low": candle[3],
                "close": candle[4], "volume": candle[5],
                "open_interest": candle[6] if len(candle) > 6 else None,
                "source": "FYERS_HISTORY", "fetched_at": datetime.now(timezone.utc).isoformat()
            })
        for offset in range(0, len(batch), 500):
            chunk = batch[offset:offset+500]
            query = "/rest/v1/nmg_option_candles?on_conflict=symbol,candle_at"
            rest(query, "POST", chunk, "resolution=merge-duplicates,return=minimal")
            saved += len(chunk)
    cutoff = (now.date() - timedelta(days=KEEP_DAYS)).isoformat()
    rest("/rest/v1/nmg_option_candles?candle_at=lt." + urllib.parse.quote(cutoff + "T00:00:00+05:30", safe=""), "DELETE", None, "return=minimal")
    print("NMG candle collector complete", now.isoformat(), "contracts", len(contracts), "rows_upserted", saved)

if __name__ == "__main__":
    run()
