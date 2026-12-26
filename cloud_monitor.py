import json
import os
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import yfinance as yf

IST = "Asia/Kolkata"
OUT = Path("reports")
OUT.mkdir(exist_ok=True)

STOCKS = {
    "Adani Enterprises":"ADANIENT.NS","Adani Ports":"ADANIPORTS.NS","Apollo Hospitals":"APOLLOHOSP.NS",
    "Asian Paints":"ASIANPAINT.NS","Axis Bank":"AXISBANK.NS","Bajaj Auto":"BAJAJ-AUTO.NS",
    "Bajaj Finance":"BAJFINANCE.NS","Bajaj Finserv":"BAJAJFINSV.NS","Bharat Electronics":"BEL.NS",
    "Bharti Airtel":"BHARTIARTL.NS","Cipla":"CIPLA.NS","Coal India":"COALINDIA.NS",
    "Dr Reddy's":"DRREDDY.NS","Eicher Motors":"EICHERMOT.NS","Eternal":"ETERNAL.NS",
    "Grasim":"GRASIM.NS","HCL Technologies":"HCLTECH.NS","HDFC Bank":"HDFCBANK.NS",
    "HDFC Life":"HDFCLIFE.NS","Hero MotoCorp":"HEROMOTOCO.NS","Hindalco":"HINDALCO.NS",
    "Hindustan Unilever":"HINDUNILVR.NS","ICICI Bank":"ICICIBANK.NS","Infosys":"INFY.NS",
    "ITC":"ITC.NS","Jio Financial":"JIOFIN.NS","JSW Steel":"JSWSTEEL.NS",
    "Kotak Mahindra Bank":"KOTAKBANK.NS","Larsen & Toubro":"LT.NS","Mahindra & Mahindra":"M&M.NS",
    "Maruti Suzuki":"MARUTI.NS","Max Healthcare":"MAXHEALTH.NS","Nestle India":"NESTLEIND.NS",
    "NTPC":"NTPC.NS","ONGC":"ONGC.NS","Power Grid":"POWERGRID.NS","Reliance Industries":"RELIANCE.NS",
    "SBI":"SBIN.NS","Shriram Finance":"SHRIRAMFIN.NS","Sun Pharma":"SUNPHARMA.NS",
    "Tata Consumer":"TATACONSUM.NS","Tata Motors":"TMPV.NS","Tata Steel":"TATASTEEL.NS",
    "TCS":"TCS.NS","Tech Mahindra":"TECHM.NS","Trent":"TRENT.NS","Titan":"TITAN.NS",
    "UltraTech Cement":"ULTRACEMCO.NS","Wipro":"WIPRO.NS","IndiGo":"INDIGO.NS"
}
GLOBAL = {"Nifty 50":"^NSEI","Dow Jones":"^DJI","NASDAQ":"^IXIC","S&P 500":"^GSPC",
          "Nikkei 225":"^N225","Hang Seng":"^HSI","FTSE 100":"^FTSE","DAX":"^GDAXI","KOSPI":"^KS11"}
ALL = {**GLOBAL, **STOCKS}
tickers = list(ALL.values())
now = datetime.now(timezone.utc).astimezone(__import__("zoneinfo").ZoneInfo(IST))

data = yf.download(tickers=tickers, period="5d", interval="1d", group_by="ticker",
                   auto_adjust=False, threads=True, progress=False, timeout=25)
rows = []
for name, symbol in ALL.items():
    try:
        frame = data[symbol].dropna(subset=["Close"]) if isinstance(data.columns, pd.MultiIndex) and symbol in data.columns.get_level_values(0) else pd.DataFrame()
        if frame.empty and len(tickers) == 1:
            frame = data.dropna(subset=["Close"])
        if frame.empty:
            rows.append({"name": name, "symbol": symbol, "status": "unavailable"})
            continue
        last = frame.iloc[-1]
        prev = frame.iloc[-2] if len(frame) > 1 else None
        close = float(last["Close"])
        previous = float(prev["Close"]) if prev is not None else None
        rows.append({
            "name": name, "symbol": symbol, "status": "ok",
            "latest": round(close, 2),
            "change_pct": round((close / previous - 1) * 100, 2) if previous else None,
            "open": round(float(last["Open"]), 2) if pd.notna(last["Open"]) else None,
            "high": round(float(last["High"]), 2) if pd.notna(last["High"]) else None,
            "low": round(float(last["Low"]), 2) if pd.notna(last["Low"]) else None,
            "volume": int(last["Volume"]) if pd.notna(last["Volume"]) else None,
            "candle_date": str(frame.index[-1])
        })
    except Exception:
        rows.append({"name": name, "symbol": symbol, "status": "unavailable"})

indices = [r for r in rows if r["name"] in GLOBAL]
stocks = [r for r in rows if r["name"] in STOCKS]
valid = [r for r in stocks if r.get("status") == "ok" and r.get("change_pct") is not None]
gainers = sorted(valid, key=lambda x: x["change_pct"], reverse=True)[:5]
losers = sorted(valid, key=lambda x: x["change_pct"])[:5]
adv = sum(1 for r in valid if r["change_pct"] > 0)
dec = sum(1 for r in valid if r["change_pct"] < 0)
flat = len(valid) - adv - dec
payload = {
    "generated_at_ist": now.isoformat(),
    "data_source": "Yahoo Finance (indicative; delayed/unavailable data possible)",
    "schedule": "Every 30 minutes, 24x7; source publishes only when market data is available",
    "market_breadth": {"advances": adv, "declines": dec, "unchanged": flat},
    "indices": indices, "nifty50_companies": stocks,
    "top_gainers": gainers, "top_losers": losers
}
(OUT / "latest.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
lines = [
    "# NMG Daily Market Report",
    "",
    f"- रिपोर्ट तैयार: {now.strftime('%d-%m-%Y %I:%M %p IST')}",
    "- डेटा स्रोत: Yahoo Finance; डेटा delayed या unavailable हो सकता है।",
    "- यह शैक्षणिक बाजार-सार है, निवेश सलाह या guaranteed signal नहीं।",
    "",
    "## Market Breadth",
    f"- Advances: {adv} | Declines: {dec} | Unchanged: {flat}",
    "",
    "## प्रमुख इंडेक्स"
]
for r in indices:
    if r.get("status") == "ok":
        ch = f'{r.get("change_pct"):+.2f}%' if r.get("change_pct") is not None else "बदलाव उपलब्ध नहीं"
        lines.append(f'- {r["name"]}: {r["latest"]:,.2f} ({ch})')
    else:
        lines.append(f'- {r["name"]}: डेटा उपलब्ध नहीं')
lines += ["", "## Top Gainers"]
lines += [f'- {r["name"]}: {r["change_pct"]:+.2f}%' for r in gainers] or ["- पर्याप्त डेटा उपलब्ध नहीं"]
lines += ["", "## Top Losers"]
lines += [f'- {r["name"]}: {r["change_pct"]:+.2f}%' for r in losers] or ["- पर्याप्त डेटा उपलब्ध नहीं"]
lines += ["", "## Data Coverage", f"- Nifty 50 कंपनियों में {len(valid)}/{len(stocks)} के बदलाव उपलब्ध।",
          "- Global indices की नवीनतम उपलब्ध candle अलग-अलग time zones/market sessions की हो सकती है.",
          "- बाजार बंद होने पर नया कारोबार डेटा नहीं बनता; अंतिम उपलब्ध candle दिखाई जाती है."]
(OUT / "daily-report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"Updated report at {now.isoformat()}; indices={len(indices)}, stocks_ok={len(valid)}/{len(stocks)}")
