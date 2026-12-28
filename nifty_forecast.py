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
        close_series = bars["Close"].astype(float)
        for forecast in forecasts:
            if forecast.get("forecast_id") in evaluated_ids:
                continue
            target = pd.Timestamp(forecast["target_time"])
            ready = bars[bars.index >= target]
            if ready.empty:
                continue
            actual_bar = ready.iloc[0]
            actual_time = ready.index[0]
            actual = float(actual_bar["Close"])
            entry = float(forecast["entry_level"])
            change = actual - entry
            actual_dir = "UP" if change > 0 else "DOWN" if change < 0 else "FLAT"
            predicted_dir = forecast["predicted_direction"]
            # Explain the observed move using only measured post-forecast price action.
            prior = bars[bars.index <= pd.Timestamp(forecast["source_bar_time"])]
            post = bars[(bars.index > pd.Timestamp(forecast["source_bar_time"])) & (bars.index <= actual_time)]
            post_returns = post["Close"].astype(float).pct_change().dropna() if not post.empty else pd.Series(dtype=float)
            post_ranges = (post["High"].astype(float) - post["Low"].astype(float)).dropna() if not post.empty else pd.Series(dtype=float)
            actual_ema5 = float(close_series.loc[:actual_time].ewm(span=5, adjust=False).mean().iloc[-1])
            actual_ema13 = float(close_series.loc[:actual_time].ewm(span=13, adjust=False).mean().iloc[-1])
            actual_momentum = float(close_series.loc[:actual_time].iloc[-1] / close_series.loc[:actual_time].iloc[-4] - 1) if len(close_series.loc[:actual_time]) >= 4 else 0.0
            technical_reasons = []
            if actual_ema5 > actual_ema13:
                technical_reasons.append("अंतिम समय पर EMA-5, EMA-13 से ऊपर था: short-term trend सकारात्मक रहा।")
            elif actual_ema5 < actual_ema13:
                technical_reasons.append("अंतिम समय पर EMA-5, EMA-13 से नीचे था: short-term trend कमजोर रहा।")
            else:
                technical_reasons.append("EMA-5 और EMA-13 लगभग बराबर थे: trend स्पष्ट नहीं था।")
            if actual_momentum > 0.00025:
                technical_reasons.append("अंतिम candles का momentum सकारात्मक था।")
            elif actual_momentum < -0.00025:
                technical_reasons.append("अंतिम candles का momentum नकारात्मक था।")
            else:
                technical_reasons.append("अंतिम candles में momentum सीमित रहा।")
            realized_range = float(post_ranges.median()) if not post_ranges.empty else 0.0
            if realized_range > float(forecast.get("reasons", {}).get("median_5m_range", 0)) * 1.5:
                technical_reasons.append("इस अवधि में candle range सामान्य से बड़ी रही: volatility बढ़ी।")
            elif realized_range > 0:
                technical_reasons.append("इस अवधि की candle range सामान्य के आसपास/कम रही।")
            direction_hit = (actual_dir == predicted_dir) if predicted_dir != "SIDEWAYS" else abs(change) <= float(forecast.get("sideways_threshold", 0))
            if direction_hit:
                verdict = "Forecast सही दिशा/sideways सीमा में रहा।"
            else:
                verdict = "Forecast गलत रहा: वास्तविक चाल अनुमानित दिशा या sideways सीमा से अलग निकली।"
            new_evals.append({
                "forecast_id": forecast["forecast_id"], "evaluated_at_ist": now.isoformat(),
                "actual_bar_time": actual_time.isoformat(), "entry_level": entry,
                "actual_level": round(actual, 2), "actual_change_points": round(change, 2),
                "actual_direction": actual_dir, "predicted_direction": predicted_dir,
                "direction_hit": direction_hit,
                "range_hit": float(forecast["predicted_low"]) <= actual <= float(forecast["predicted_high"]),
                "absolute_error_points": round(abs(actual - float(forecast["expected_level"])), 2),
                "result_explanation": verdict,
                "why_actual_moved": technical_reasons,
                "observed_metrics": {"ema5": round(actual_ema5, 2), "ema13": round(actual_ema13, 2),
                                     "momentum_15m_pct": round(actual_momentum * 100, 4),
                                     "median_5m_range_during_horizon": round(realized_range, 2)},
                "causal_limit": "यह technical price-action explanation है; केवल candles से news/fundamental कारण सिद्ध नहीं होते।",
                "source": "Yahoo Finance 5m; indicative and potentially delayed"
            })
        append_jsonl(ep, new_evals)

        created = 0
        # Anchor to observed candle time because GitHub schedule starts can be delayed.
        # Create one forecast at each 15-minute boundary; evaluate it on a later monitor cycle.
        slot = latest_time.to_pydatetime().replace(second=0, microsecond=0)
        if slot.minute % 15 == 0 and not any(x.get("forecast_id") == slot.strftime("%Y%m%d-%H%M") for x in forecasts):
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
            trend_reason = "EMA-5, EMA-13 से ऊपर है" if ema5 > ema13 else "EMA-5, EMA-13 से नीचे है" if ema5 < ema13 else "EMA trend लगभग neutral है"
            momentum_reason = "पिछले 15 मिनट का momentum सकारात्मक है" if mom > 0.00025 else "पिछले 15 मिनट का momentum नकारात्मक है" if mom < -0.00025 else "पिछले 15 मिनट का momentum कमजोर/neutral है"
            direction_reason = ("दोनों संकेत ऊपर की ओर हैं, इसलिए UP चुना।" if direction == "UP" else
                                "दोनों संकेत नीचे की ओर हैं, इसलिए DOWN चुना।" if direction == "DOWN" else
                                "trend और momentum में पर्याप्त एकमत नहीं, इसलिए SIDEWAYS चुना।")
            forecast = {
                "forecast_id": slot.strftime("%Y%m%d-%H%M"),
                "created_at_ist": now.isoformat(), "source_bar_time": latest_time.isoformat(),
                "target_time": (slot + timedelta(minutes=15)).isoformat(),
                "entry_level": round(last, 2), "expected_level": round(expected, 2),
                "predicted_low": round(min(last, expected) - band, 2),
                "predicted_high": round(max(last, expected) + band, 2),
                "predicted_direction": direction, "confidence_pct": 55 if direction == "SIDEWAYS" else 58,
                "sideways_threshold": round(typical_range * 0.7, 2),
                "method": "15-minute forecast: EMA 5/13 + 15m momentum + median 5m range; experimental baseline",
                "reasons": {
                    "ema5": round(ema5, 2), "ema13": round(ema13, 2),
                    "momentum_15m_pct": round(mom * 100, 4), "median_5m_range": round(typical_range, 2),
                    "trend_explanation": trend_reason, "momentum_explanation": momentum_reason,
                    "decision_explanation": direction_reason,
                    "range_explanation": "Range पिछले 20 पांच-मिनट candles की median High-Low से निकाली गई।",
                    "limitations": "यह केवल technical baseline है; option-chain, live news और institutional flows इस score में शामिल नहीं हैं।"
                },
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
