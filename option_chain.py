import json, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo
import pandas as pd
import streamlit as st

IST=ZoneInfo("Asia/Kolkata")
ALIASES={"strike":["strike","strike price"],"option_type":["option_type","option type","type","ce/pe"],"ltp":["ltp","last price"],"bid_price":["bid_price","bid price","bid"],"bid_qty":["bid_qty","bid qty","buy qty"],"ask_price":["ask_price","ask price","ask"],"ask_qty":["ask_qty","ask qty","sell qty"],"volume":["volume"],"oi":["oi","open interest"],"change_oi":["change_oi","change in oi","change oi"],"iv":["iv"],"expiry":["expiry","expiry date"]}
def normalise(df):
    cols={str(c).strip().lower():c for c in df.columns}; ren={}
    for target,names in ALIASES.items():
        for n in names:
            if n in cols: ren[cols[n]]=target; break
    d=df.rename(columns=ren).copy()
    missing=[x for x in ["strike","option_type","ltp"] if x not in d]
    if missing: raise ValueError("Required columns missing: "+", ".join(missing))
    d["option_type"]=d.option_type.astype(str).str.upper().str.strip().replace({"CALL":"CE","PUT":"PE"})
    d=d[d.option_type.isin(["CE","PE"])].copy()
    for c in ["strike","ltp","bid_price","bid_qty","ask_price","ask_qty","volume","oi","change_oi","iv"]:
        if c not in d: d[c]=float("nan")
        d[c]=pd.to_numeric(d[c].astype(str).str.replace(",","",regex=False),errors="coerce")
    d=d.dropna(subset=["strike","ltp"])
    if d.empty: raise ValueError("Valid CE/PE rows not found")
    return d.sort_values(["strike","option_type"]).reset_index(drop=True)
def pain(d):
    p=d.pivot_table(index="strike",columns="option_type",values="oi",aggfunc="sum").fillna(0)
    if p.empty:return None
    costs={}
    for s in p.index:
        costs[s]=sum(max(s-k,0)*r.get("CE",0)+max(k-s,0)*r.get("PE",0) for k,r in p.iterrows())
    return min(costs,key=costs.get)
def ai(prompt,key):
    url="https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent"
    body=json.dumps({"contents":[{"parts":[{"text":prompt}]}],"generationConfig":{"temperature":0.2,"maxOutputTokens":1300}}).encode()
    req=urllib.request.Request(url,data=body,headers={"Content-Type":"application/json","x-goog-api-key":key},method="POST")
    with urllib.request.urlopen(req,timeout=45) as r: return json.loads(r.read().decode())["candidates"][0]["content"]["parts"][0]["text"]
def fyers_connection_panel():
    """Daily FYERS OAuth login with a stateless, signed OAuth state."""
    import secrets
    import hashlib
    import hmac
    import time
    from fyers_apiv3 import fyersModel

    app_id = str(st.secrets.get("FYERS_APP_ID", "")).strip()
    secret_key = str(st.secrets.get("FYERS_SECRET_ID", "")).strip()
    redirect_uri = str(st.secrets.get(
        "FYERS_REDIRECT_URI",
        "https://nifty-ai-market-system-ahuxqxmjgfqynoc5mjj9aa.streamlit.app/"
    )).strip()

    st.subheader("🔌 FYERS Live Connection")
    if not app_id or not secret_key:
        st.warning("FYERS credentials अभी सेट नहीं हैं। Streamlit Cloud → Settings → Secrets में FYERS_APP_ID, FYERS_SECRET_ID और FYERS_REDIRECT_URI जोड़ें।")
        return

    if "fyers_access_token" not in st.session_state:
        st.session_state.fyers_access_token = ""

    params = st.query_params
    auth_code = params.get("auth_code", "")
    returned_state = params.get("state", "")

    def make_signed_state():
        payload = str(int(time.time())) + "." + secrets.token_urlsafe(18)
        signature = hmac.new(secret_key.encode(), payload.encode(), hashlib.sha256).hexdigest()
        return payload + "." + signature

    def valid_signed_state(value):
        try:
            issued, nonce, signature = value.split(".", 2)
            payload = issued + "." + nonce
            expected = hmac.new(secret_key.encode(), payload.encode(), hashlib.sha256).hexdigest()
            age = int(time.time()) - int(issued)
            return 0 <= age <= 900 and hmac.compare_digest(expected, signature)
        except Exception:
            return False

    if auth_code:
        if not returned_state or not valid_signed_state(returned_state):
            st.error("FYERS login state verify नहीं हुआ। सुरक्षा के लिए token नहीं बनाया गया। Connect FYERS फिर से दबाएँ।")
        else:
            try:
                session = fyersModel.SessionModel(
                    client_id=app_id,
                    secret_key=secret_key,
                    redirect_uri=redirect_uri,
                    response_type="code",
                    grant_type="authorization_code"
                )
                session.set_token(auth_code)
                result = session.generate_token()
                token = result.get("access_token", "") if isinstance(result, dict) else ""
                if isinstance(result, dict) and result.get("s") == "ok" and token:
                    st.session_state.fyers_access_token = token
                    st.session_state.fyers_connected_at = datetime.now(IST).isoformat()
                    st.success("FYERS authentication सफल! इस browser session में token उपलब्ध है।")
                else:
                    st.error("FYERS token नहीं मिला: " + str(result.get("message", "Unknown response")))
            except Exception as exc:
                st.error("FYERS authentication पूरा नहीं हुआ: " + str(exc)[:300])
        st.query_params.clear()

    if st.session_state.fyers_access_token:
        st.success("FYERS authenticated • इस session में token उपलब्ध")
        st.caption("FYERS token रोज़ 6:30 AM पर expire होता है। Browser/session reset होने पर दोबारा connect करना पड़ सकता है।")
        if st.button("Disconnect FYERS", key="fyers_disconnect"):
            st.session_state.fyers_access_token = ""
            st.session_state.pop("fyers_connected_at", None)
            st.rerun()
    else:
        if st.button("🔐 Connect FYERS", type="primary", key="fyers_connect"):
            try:
                state = make_signed_state()
                login_session = fyersModel.SessionModel(
                    client_id=app_id,
                    secret_key=secret_key,
                    redirect_uri=redirect_uri,
                    response_type="code",
                    grant_type="authorization_code",
                    state=state
                )
                login_url = login_session.generate_authcode()
                st.link_button("FYERS Login खोलें", login_url, use_container_width=True)
                st.info("FYERS Login पर PIN/2FA पूरा करें। वापस आने पर signed state अपने-आप verify होगी।")
            except Exception as exc:
                st.error("FYERS login link नहीं बन पाया: " + str(exc)[:300])

def render():
    st.markdown('<div class="nmg-hero"><div class="nmg-kicker">NMG • DERIVATIVES RESEARCH</div><div class="nmg-hero-title">NIFTY OPTION CHAIN INTELLIGENCE</div><div class="nmg-hero-sub">OI • PCR • Volume • Bid/ask depth • Strike pressure • AI research</div><div class="nmg-live-line">DATA-FIRST ANALYSIS • NO ORDER EXECUTION</div></div>',unsafe_allow_html=True)
    fyers_connection_panel()
    st.warning("FYERS authentication panel तैयार है। Live option-chain feed अभी अलग से जोड़ना बाकी है; कोई live price/OI/depth गढ़कर नहीं दिखेगा। फिलहाल CSV upload से analysis उपलब्ध है।")
    template=pd.DataFrame(columns=["expiry","strike","option_type","ltp","bid_price","bid_qty","ask_price","ask_qty","volume","oi","change_oi","iv"])
    st.download_button("CSV template डाउनलोड करें",template.to_csv(index=False).encode("utf-8-sig"),"nmg_option_chain_template.csv","text/csv")
    up=st.file_uploader("Option-chain CSV upload करें",type=["csv"])
    if up is None:
        st.info("Minimum columns: strike, option_type (CE/PE), ltp. बेहतर analysis के लिए bid_price, bid_qty, ask_price, ask_qty, volume, oi, change_oi और iv भी दें।")
        st.caption("यह अभी CSV analysis है, automatic live stream या permanent collector नहीं।")
        return
    try:d=normalise(pd.read_csv(up))
    except Exception as e:st.error("CSV error: "+str(e));return
    now=datetime.now(IST); expiry=str(d.expiry.dropna().iloc[0]) if "expiry" in d and d.expiry.notna().any() else "Not supplied"
    st.caption(f"Uploaded CSV • {now:%d-%m-%Y %H:%M:%S} IST • Expiry: {expiry} • {len(d)} rows")
    p=d.pivot_table(index="strike",columns="option_type",values="oi",aggfunc="sum").fillna(0)
    ce=float(p["CE"].sum()) if "CE" in p else 0; pe=float(p["PE"].sum()) if "PE" in p else 0
    pcr=pe/ce if ce else None; vol=float(d.volume.fillna(0).sum()); mp=pain(d)
    spot=st.number_input("NIFTY spot level (optional)",min_value=0.0,value=0.0,step=1.0)
    atm=min(d.strike.unique(),key=lambda x:abs(x-spot)) if spot else None
    a,b,c,e,f=st.columns(5);a.metric("CE OI",f"{ce:,.0f}" if ce else "N/A");b.metric("PE OI",f"{pe:,.0f}" if pe else "N/A");c.metric("PCR",f"{pcr:.3f}" if pcr is not None else "N/A");e.metric("Volume",f"{vol:,.0f}" if vol else "N/A");f.metric("Max Pain",f"{mp:,.0f}" if mp is not None else "N/A")
    st.caption("Nearest ATM: "+(f"{atm:,.0f}" if atm is not None else "Spot not supplied"))
    s=d.pivot_table(index="strike",columns="option_type",values=["oi","change_oi","volume"],aggfunc="sum");s.columns=[f"{x}_{y}" for x,y in s.columns];s=s.reset_index()
    for c in ["oi_CE","oi_PE","change_oi_CE","change_oi_PE","volume_CE","volume_PE"]:
        if c not in s:s[c]=float("nan")
    l,r=st.columns(2)
    with l:
        st.write("Top Call OI");st.dataframe(s.nlargest(10,"oi_CE"),use_container_width=True,hide_index=True)
        st.write("Top Put OI");st.dataframe(s.nlargest(10,"oi_PE"),use_container_width=True,hide_index=True)
    with r:
        st.write("Largest Call OI addition");st.dataframe(s.nlargest(10,"change_oi_CE"),use_container_width=True,hide_index=True)
        st.write("Largest Put OI addition");st.dataframe(s.nlargest(10,"change_oi_PE"),use_container_width=True,hide_index=True)
    st.subheader("Visible bid/ask depth")
    st.dataframe(d,use_container_width=True,hide_index=True)
    bq=float(d.bid_qty.fillna(0).sum());aq=float(d.ask_qty.fillna(0).sum())
    st.metric("Uploaded depth imbalance",f"{(bq-aq)/(bq+aq):+.1%}" if bq+aq else "N/A")
    st.caption("Uploaded visible quantities ही हैं; यह full exchange order book या executed trades नहीं।")
    st.subheader("15–30 minute snapshot history")
    if "nmg_chain_history" not in st.session_state:st.session_state.nmg_chain_history=[]
    fp=(now.strftime("%Y-%m-%d %H:%M"),len(d),round(float(d.ltp.sum()),3),round(float(d.oi.fillna(0).sum()),2))
    if not st.session_state.nmg_chain_history or st.session_state.nmg_chain_history[-1]["fp"]!=fp:
        st.session_state.nmg_chain_history.append({"fp":fp,"time":now,"PCR":pcr,"CE OI":ce,"PE OI":pe})
        st.session_state.nmg_chain_history=st.session_state.nmg_chain_history[-60:]
    hist=st.session_state.nmg_chain_history
    if len(hist)>1:st.line_chart(pd.DataFrame([{k:v for k,v in x.items() if k!="fp"} for x in hist]).set_index("time"))
    else:st.info("15–30 minute comparison के लिए अलग-अलग समय पर दो या अधिक snapshots upload करें। History केवल इस browser session में है।")
    if st.button("🤖 AI Option Chain Analysis करें",type="primary"):
        key=str(st.secrets.get("GEMINI_API_KEY",""))
        if not key:st.error("Streamlit Secrets में GEMINI_API_KEY सेट करें।")
        else:
            evidence={"loaded_at":now.isoformat(),"expiry":expiry,"spot":spot or None,"CE_OI":ce,"PE_OI":pe,"PCR":pcr,"volume":vol,"max_pain":mp,"top_call_oi":s.nlargest(5,"oi_CE").to_dict("records"),"top_put_oi":s.nlargest(5,"oi_PE").to_dict("records"),"depth_available":bool(d[["bid_qty","ask_qty"]].notna().any().any()),"snapshots":len(hist)}
            prompt="Hindi research report. Only use this JSON. Explain data quality, CE/PE OI, PCR context, possible OI zones, volume and OI change, depth limitations, and bullish/bearish/sideways next-15-minute scenarios with invalidation evidence. If history is insufficient say flow change cannot be confirmed. Never fabricate values, probabilities, predictions or buy/sell instructions. Do not call resting book quantities executed trades. Separate facts, inference and uncertainty.\n"+json.dumps(evidence,ensure_ascii=False,default=str)
            try:
                with st.spinner("AI data cross-check कर रहा है..."):st.markdown(ai(prompt,key))
            except Exception as ex:st.error("AI analysis failed: "+str(ex))
    st.download_button("Processed CSV डाउनलोड करें",d.to_csv(index=False).encode("utf-8-sig"),"nmg_processed_option_chain.csv","text/csv")
    st.caption("Analytics only • No order placement • No auto buy/sell • No guaranteed forecast.")
