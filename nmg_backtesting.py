"""NMG Historical Replay: transparent long-premium momentum research baseline.
No look-ahead: signal features use current/prior candles; outcome uses later candles.
Gross returns only; this is not a validated CE/PE recommendation engine.
"""
import json
import urllib.parse
import urllib.request
from datetime import date, timedelta
import pandas as pd
import streamlit as st

def load_history(days=45, page_size=1000):
    base=str(st.secrets.get("SUPABASE_URL","")).rstrip("/")
    key=str(st.secrets.get("SUPABASE_SERVICE_ROLE_KEY",""))
    if not base or not key:
        raise RuntimeError("Supabase server credentials are missing in Streamlit Secrets.")
    start=(date.today()-timedelta(days=int(days))).isoformat()+"T00:00:00+05:30"
    rows=[]; offset=0
    while True:
        params={"select":"symbol,candle_at,option_type,strike,expiry,open,high,low,close,volume,open_interest",
                "candle_at":"gte."+start,"limit":str(page_size),"offset":str(offset),"order":"candle_at.asc"}
        url=base+"/rest/v1/nmg_option_candles?"+urllib.parse.urlencode(params)
        req=urllib.request.Request(url,headers={"apikey":key,"Authorization":"Bearer "+key,"Accept":"application/json"})
        with urllib.request.urlopen(req,timeout=30) as response:
            batch=json.loads(response.read().decode() or "[]")
        if not batch: break
        rows.extend(batch)
        if len(batch)<page_size or len(rows)>=50000: break
        offset+=len(batch)
    if not rows: return pd.DataFrame()
    d=pd.DataFrame(rows)
    for col in ("open","high","low","close","volume","open_interest","strike"):
        d[col]=pd.to_numeric(d[col],errors="coerce")
    d["candle_at"]=pd.to_datetime(d["candle_at"],utc=True,errors="coerce")
    d=d.dropna(subset=["symbol","candle_at","close"])
    return d.sort_values(["symbol","candle_at"]).drop_duplicates(["symbol","candle_at"],keep="last").reset_index(drop=True)

def replay_premium_momentum(frame,horizon=10,momentum_bars=5,cooldown=15):
    if frame.empty: return pd.DataFrame()
    results=[]
    for symbol,g0 in frame.groupby("symbol",sort=False):
        g=g0.sort_values("candle_at").reset_index(drop=True).copy()
        if len(g)<momentum_bars+horizon+22: continue
        g["mom_pct"]=(g.close/g.close.shift(momentum_bars)-1)*100
        g["oi_delta"]=g.open_interest-g.open_interest.shift(momentum_bars)
        g["vol_ref"]=g.volume.rolling(20,min_periods=10).median().shift(1)
        last=-cooldown
        for i in range(momentum_bars+20,len(g)-horizon):
            r=g.iloc[i]
            if pd.isna(r.mom_pct) or pd.isna(r.oi_delta) or pd.isna(r.vol_ref): continue
            if not (r.mom_pct>=0.40 and r.oi_delta>0 and r.volume>=r.vol_ref): continue
            if i-last<cooldown: continue
            entry=float(r.close); exitp=float(g.iloc[i+horizon].close)
            if entry<=0 or exitp<=0: continue
            results.append({"symbol":symbol,"option_type":r.get("option_type"),"strike":r.get("strike"),
                "expiry":r.get("expiry"),"signal_time":r.candle_at,"entry_premium":entry,
                "exit_time":g.iloc[i+horizon].candle_at,"exit_premium":exitp,
                "horizon_candles":horizon,"momentum_5m_pct":float(r.mom_pct),
                "oi_change_5m":float(r.oi_delta),"volume":float(r.volume) if pd.notna(r.volume) else None,
                "gross_return_pct":(exitp/entry-1)*100,"data_status":"historical_replay"})
            last=i
    return pd.DataFrame(results)

def render_backtest():
    st.subheader("Historical Replay • Research Lab")
    st.warning("यह केवल एक पारदर्शी long-premium momentum baseline है—अभी NIFTY direction या सही CE/PE चुनने वाला validated engine नहीं। Gross परिणामों में brokerage, spread और slippage शामिल नहीं हैं।")
    a,b=st.columns(2)
    days=a.selectbox("इतिहास (calendar days)",[7,15,30,45],index=3,key="nmg_bt_days")
    horizon=b.selectbox("Exit horizon (1-minute candles)",[5,10,15],index=1,key="nmg_bt_horizon")
    if st.button("पुराने डेटा पर Replay चलाएँ",type="primary",key="nmg_run_backtest"):
        try:
            with st.spinner("Supabase candles पढ़कर historical replay चल रहा है..."):
                hist=load_history(days); trades=replay_premium_momentum(hist,horizon=horizon)
            st.session_state["nmg_bt_history"]=hist; st.session_state["nmg_bt_trades"]=trades
            st.success(f"Replay पूरा: {len(hist):,} candle rows और {len(trades):,} signals.")
        except Exception as exc: st.error("Replay नहीं चल पाया: "+str(exc)[:350])
    hist=st.session_state.get("nmg_bt_history"); trades=st.session_state.get("nmg_bt_trades")
    if hist is None: return
    if hist.empty: st.info("चुनी अवधि में कोई candle data नहीं मिला।"); return
    st.caption(f"Coverage: {hist.candle_at.min()} से {hist.candle_at.max()} UTC • {hist.symbol.nunique()} contracts • {len(hist):,} rows")
    if trades is None or trades.empty: st.info("इस fixed filter से कोई signal नहीं मिला। परिणाम अच्छा दिखाने के लिए threshold मनमाने ढंग से न बदलें।"); return
    wins=int((trades.gross_return_pct>0).sum()); n=len(trades)
    c1,c2,c3,c4=st.columns(4)
    c1.metric("Signals",f"{n:,}"); c2.metric("Gross win rate",f"{wins/n*100:.1f}%")
    c3.metric("Average gross move",f"{trades.gross_return_pct.mean():+.2f}%")
    c4.metric("Median gross move",f"{trades.gross_return_pct.median():+.2f}%")
    st.caption(f"Positive: {wins} • Non-positive: {n-wins} • Net profitability अभी प्रमाणित नहीं है।")
    st.dataframe(trades.tail(300),use_container_width=True,hide_index=True)
    st.download_button("Replay CSV डाउनलोड करें",trades.to_csv(index=False).encode("utf-8"),"nmg_historical_replay.csv","text/csv")
    st.markdown("अगला चरण: out-of-sample split, expiry-aware contract selection, bid/ask, charges/slippage और NIFTY spot/futures confirmation.")
