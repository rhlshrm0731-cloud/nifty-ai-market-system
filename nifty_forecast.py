import json
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf

IST = ZoneInfo("Asia/Kolkata")
HISTORY = Path("reports/history")
HISTORY.mkdir(parents=True, exist_ok=True)


def read_jsonl(path):
    if not path.exists():
        return []
    result = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            result.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return result


def append_jsonl(path, rows):
    if rows:
        with path.open("a", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")


def run_cycle():
    now = datetime.now(IST)
    if now.weekday() >= 5 or now.time() < datetime.strptime("09:15", "%H:%M").time() or now.time() > datetime.strptime("15:30", "%H:%M").time():
        return {"status": "market_closed", "created": 0, "evaluated": 0}

    try:
        bars = yf.download("^NSEI", period="5d", interval="5m", auto_adjust=False,
                           progress=False, threads=False, timeout=25)
        if bars is None or bars.empty:
            return {"status": "no_data", "created": 0, "evaluated": 0}
        if isinstance(bars.columns, pd.MultiIndex):
            bars.columns = bars.columns.get_level_values(0)
        bars = bars.dropna(subset=["Close"]).copy()
        if len(bars) < 25:
            return {"status": "insufficient_data", "created": 0, "evaluated": 0}
        bars.index = pd.to_datetime(bars.index)
        if bars.index.tz is None:
            bars.index = bars.index.tz_localize("UTC").tz_convert(IST)
        else:
            bars.index = bars.index.tz_convert(IST)
        latest_time = bars.index[-1]
        age = (now - latest_time.to_pydatetime()).total_seconds() / 60
        if age > 12:
            return {"status": "stale_data", "data_time": latest_time.isoformat(),
                    "age_minutes": round(age, 1), "created": 0, "evaluated": 0}

        fp = HISTORY / "nifty-forecasts.jsonl"
        ep = HISTORY / "nifty-evaluations.jsonl"
        forecasts = read_jsonl(fp)
        old_evals = read_jsonl(ep)
        evaluated_ids = {x.get("forecast_id") for x in old_evals}
        new_evals = []
        for f in forecasts:
            if f.get("forecast_id") in evaluated_ids:
                continue
            target = pd.Timestamp(f["target_time"])
            ready = bars[bars.index >= target]
            if ready.empty:
                continue
            actual_bar = ready.iloc[0]
            actual_time = ready.index[0]
            actual = float(actual_bar["Close"])
            entry = float(f["entry_level"])
            change = actual - entry
            actual_dir = "UP" if change > 0 else "DOWN" if change < 0 else "FLAT"
            predicted_dir = f["predicted_direction"]
            new_evals.append({
                "forecast_id": f["forecast_id"], "evaluated_at_ist": now.isoformat(),
                "actual_bar_time": actual_time.isoformat(), "entry_level": entry,
                "actual_level": round(actual, 2), "actual_change_points": round(change, 2),
                "actual_direction": actual_dir, "predicted_direction": predicted_dir,
                "direction_hit": actual_dir == predicted_dir if predicted_dir != "SIDEWAYS" else abs(change) <= f["sideways_threshold"],
                "range_hit": f["predicted_low"] <= actual <= f["predicted_high"],
                "absolute_error_points": round(abs(actual - f["expected_level"]), 2),
                "source": "Yahoo Finance 5m; indicative and potentially delayed"
            })
        append_jsonl(ep, new_evals)

        created = 0
        # Anchor to observed candle time because GitHub schedule starts can be delayed.
        slot = latest_time.to_pydatetime().replace(second=0, microsecond=0)
        if slot.minute % 10 == 0 and not any(x.get("forecast_id") == slot.strftime("%Y%m%d-%H%M") for x in forecasts):
            close = bars["Close"].astype(float)
            last = float(close.iloc[-1])
            ema5 = float(close.ewm(span=5, adjust=False).mean().iloc[-1])
            ema13 = float(close.ewm(span=13, adjust=False).mean().iloc[-1])
            mom = float(close.iloc[-1] / close.iloc[-4] - 1)
            ranges = (bars["High"].astype(float) - bars["Low"].astype(float)).tail(20).dropna()
            typical_range = float(ranges.median()) if not ranges.empty else last * 0.001
            score = (1 if ema5 > ema13 else -1) + (1 if mom > 0.00025 else -1 if mom < -0.00025 else 0)
            direction = "UP" if score == 2 else "DOWN" if score == -2 else "SIDEWAYS"
            move = typical_range * 1.1 * (1 if direction == "UP" else -1 if direction == "DOWN" else 0)
            band = max(typical_range * 2.0, last * 0.0003)
            expected = last + move
            forecast = {
                "forecast_id": slot.strftime("%Y%m%d-%H%M"),
                "created_at_ist": now.isoformat(), "source_bar_time": latest_time.isoformat(),
                "target_time": (slot + timedelta(minutes=15)).isoformat(),
                "entry_level": round(last, 2), "expected_level": round(expected, 2),
                "predicted_low": round(min(last, expected) - band, 2),
                "predicted_high": round(max(last, expected) + band, 2),
                "predicted_direction": direction, "confidence_pct": 55 if direction == "SIDEWAYS" else 58,
                "sideways_threshold": round(typical_range * 0.7, 2),
                "method": "EMA 5/13 + 15m momentum + median 5m range; experimental baseline",
                "reasons": {"ema5": round(ema5, 2), "ema13": round(ema13, 2),
                            "momentum_15m_pct": round(mom * 100, 4), "median_5m_range": round(typical_range, 2)},
                "source": "Yahoo Finance 5m; indicative and potentially delayed"
            }
            append_jsonl(fp, [forecast])
            created = 1
        return {"status": "ok", "created": created, "evaluated": len(new_evals),
                "forecast_count": len(forecasts) + created,
                "evaluation_count": len(old_evals) + len(new_evals),
                "latest_bar_time": latest_time.isoformat()}
    except Exception as exc:
        return {"status": "error", "message": str(exc)[:300], "created": 0, "evaluated": 0}
