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

def compare_30m_snapshots(old, current):
    """Pure, testable comparison of two FYERS snapshots; never invent missing values."""
    old_spot=old.get("spot")
    new_spot=current.get("spot")
    spot_move=((new_spot-old_spot)/old_spot*100) if old_spot and new_spot is not None else None
    old_put=old.get("put_oi")
    old_call=old.get("call_oi")
    put_now=current.get("put_oi")
    call_now=current.get("call_oi")
    put_add=(put_now-old_put) if old_put is not None and put_now is not None else None
    call_add=(call_now-old_call) if old_call is not None and call_now is not None else None
    put_pct=(put_add/old_put*100) if put_add is not None and old_put else None
    call_pct=(call_add/old_call*100) if call_add is not None and old_call else None
    before=old.get("contracts") or {}
    after=current.get("contracts") or {}
    changes=[]
    for symbol in set(before).intersection(after):
        b,a=before[symbol],after[symbol]
        bp,ap=b.get("ltp"),a.get("ltp")
        if bp is None or ap is None or bp<=0: continue
        changes.append({"Contract":symbol,"Type":a.get("type"),"Strike":a.get("strike"),
            "पुराना Premium":bp,"अभी Premium":ap,"Premium बदलाव %":(ap/bp-1)*100,
            "OI बदलाव":(a.get("oi")-b.get("oi")) if a.get("oi") is not None and b.get("oi") is not None else None})
    premium_df=pd.DataFrame(changes,columns=["Contract","Type","Strike","पुराना Premium","अभी Premium","Premium बदलाव %","OI बदलाव"])
    def median(side):
        vals=premium_df.loc[premium_df["Type"].eq(side),"Premium बदलाव %"]
        return float(vals.median()) if not vals.empty else None
    if spot_move is not None and spot_move>0.08 and put_add is not None and put_add>0 and (call_add is not None and call_add<=0):
        signal="तेजी का झुकाव"
        reason="NIFTY ऊपर गया और Put OI बढ़ा, जबकि Call OI नहीं बढ़ा/घटा। यह support बनने का संकेत हो सकता है।"
    elif spot_move is not None and spot_move<-0.08 and call_add is not None and call_add>0 and (put_add is not None and put_add<=0):
        signal="मंदी का झुकाव"
        reason="NIFTY नीचे आया और Call OI बढ़ा, जबकि Put OI नहीं बढ़ा/घटा। यह ऊपर resistance बनने का संकेत हो सकता है।"
    else:
        signal="मिला-जुला / साइडवेज"
        reason="भाव और Call-Put OI में एक जैसी दिशा की पुष्टि नहीं है; इसलिए मजबूत तेजी या मंदी कहना ठीक नहीं।"
    old_pcr=(old_put/old_call) if old_call else None
    new_pcr=(put_now/call_now) if call_now else None
    pcr_change_pct=((new_pcr/old_pcr)-1)*100 if old_pcr and new_pcr is not None else None
    return {"spot_move_pct":spot_move,"put_oi_change":put_add,"call_oi_change":call_add,
        "put_oi_change_pct":put_pct,"call_oi_change_pct":call_pct,
        "old_pcr":old_pcr,"new_pcr":new_pcr,"pcr_change_pct":pcr_change_pct,
        "ce_premium_median_pct":median("CE"),"pe_premium_median_pct":median("PE"),
        "premium_changes":premium_df,"common_contracts":len(set(before).intersection(after)),
        "signal":signal,"reason":reason}
def ai(prompt,key):
    url="https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent"
    body=json.dumps({"contents":[{"parts":[{"text":prompt}]}],"generationConfig":{"temperature":0.2,"maxOutputTokens":1300}}).encode()
    req=urllib.request.Request(url,data=body,headers={"Content-Type":"application/json","x-goog-api-key":key},method="POST")
    with urllib.request.urlopen(req,timeout=45) as r: return json.loads(r.read().decode())["candidates"][0]["content"]["parts"][0]["text"]
def fyers_connection_panel(save_shared_token=None, shared_token=""):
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
                    if save_shared_token is None:
                        raise RuntimeError("Shared token storage configured नहीं है।")
                    save_shared_token(token)
                    st.success("FYERS token server पर सुरक्षित save हो गया। सभी approved Users को shared feed मिलेगा।")
                    st.rerun()
                else:
                    st.error("FYERS token नहीं मिला: " + str(result.get("message", "Unknown response")))
            except Exception as exc:
                st.error("FYERS authentication पूरा नहीं हुआ: " + str(exc)[:300])
        st.query_params.clear()

    if shared_token:
        st.success("FYERS shared connection saved • Users को अलग login नहीं करना होगा।")
        st.caption("FYERS access token expire हो सकता है। Live API invalid-token error दे तो नीचे Reconnect FYERS दबाकर नया token बनाएं।")
    else:
        st.warning("FYERS अभी connected नहीं है। Live Option Chain और Premium Predictor के लिए Admin connection जरूरी है।")

    # Always expose OAuth reconnect, including when an expired token is still stored.
    if st.button("🔐 Connect / Reconnect FYERS", type="primary", key="fyers_connect"):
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
            st.info("FYERS Login पर PIN/2FA पूरा करें। वापस आने पर नया shared token verify होकर save होगा।")
        except Exception as exc:
            st.error("FYERS login link नहीं बन पाया: " + str(exc)[:300])

def fetch_live_fyers_chain(access_token, app_id, strike_count=20):
    """Fetch official FYERS option-chain data; never synthesize market values."""
    from fyers_apiv3 import fyersModel
    client = fyersModel.FyersModel(client_id=app_id, token=access_token, is_async=False, log_path="")
    response = client.optionchain(data={"symbol":"NSE:NIFTY50-INDEX","strikecount":int(strike_count),"timestamp":"","greeks":"1"})
    if not isinstance(response,dict) or response.get("s") != "ok":
        raise RuntimeError(str(response.get("message",response) if isinstance(response,dict) else response))
    data=response.get("data") or {}
    rows=data.get("optionsChain") or []
    if not rows: raise RuntimeError("FYERS ने option-chain rows नहीं लौटाईं।")
    frame=pd.DataFrame(rows)
    frame=frame.rename(columns={"strike_price":"strike","prev_oi":"previous_oi","oich":"change_oi","oichp":"change_oi_pct","ltpch":"ltp_change","ltpchp":"ltp_change_pct","bid":"bid_price","ask":"ask_price"})
    if "option_type" not in frame: frame["option_type"]=""
    for col in ["strike","ltp","oi","volume","bid_price","ask_price","previous_oi","change_oi","change_oi_pct","ltp_change","ltp_change_pct"]:
        if col in frame: frame[col]=pd.to_numeric(frame[col],errors="coerce")
    return data,frame

def render_live_chain(access_token,app_id):
    st.subheader("📡 Live NIFTY Option Chain • FYERS")
    try:
        from streamlit_autorefresh import st_autorefresh
        st_autorefresh(interval=60_000,key="nmg_fyers_refresh")
    except Exception: pass
    strike_count=st.slider("ATM के आसपास strikes (हर तरफ)",5,50,20,5,key="nmg_live_strikes")
    try: data,raw=fetch_live_fyers_chain(access_token,app_id,strike_count)
    except Exception as exc:
        st.error("FYERS live option-chain data उपलब्ध नहीं: "+str(exc)[:350])
        st.caption("API response उपलब्ध न होने पर कोई live value नहीं दिखाई जाएगी।")
        return
    opt_type=raw["option_type"].astype(str).str.upper()
    spot_rows=raw[opt_type.eq("")]
    spot=float(spot_rows.iloc[0]["ltp"]) if not spot_rows.empty and pd.notna(spot_rows.iloc[0].get("ltp")) else None
    spot_change_pct=float(spot_rows.iloc[0].get("fpchp")) if not spot_rows.empty and pd.notna(spot_rows.iloc[0].get("fpchp")) else (float(spot_rows.iloc[0].get("ltpchp")) if not spot_rows.empty and pd.notna(spot_rows.iloc[0].get("ltpchp")) else None)
    chain=raw[opt_type.isin(["CE","PE"])].copy()
    ce=float(data.get("callOi",chain.loc[chain.option_type.astype(str).str.upper().eq("CE"),"oi"].fillna(0).sum()) or 0)
    pe=float(data.get("putOi",chain.loc[chain.option_type.astype(str).str.upper().eq("PE"),"oi"].fillna(0).sum()) or 0)
    pcr=pe/ce if ce else None
    a,b,d,e=st.columns(4)
    a.metric("NIFTY Spot",f"{spot:,.2f}" if spot is not None else "N/A")
    b.metric("Call OI",f"{ce:,.0f}"); d.metric("Put OI",f"{pe:,.0f}"); e.metric("PCR",f"{pcr:.3f}" if pcr is not None else "N/A")
    # Plain-Hindi summary: explain the live chain before showing the raw contract table.
    ce_rows=chain[chain.option_type.astype(str).str.upper().eq("CE")].copy()
    pe_rows=chain[chain.option_type.astype(str).str.upper().eq("PE")].copy()
    st.markdown("### 🧾 आसान भाषा में Option Chain का मतलब")
    st.caption("CE = Call option • PE = Put option • LTP = अभी का आखिरी traded premium • OI = खुले contracts. OI वाले स्तर संकेत हैं, पक्के support/resistance नहीं।")
    def oi_level(rows):
        valid=rows.dropna(subset=["oi"])
        if valid.empty: return "डेटा उपलब्ध नहीं"
        row=valid.loc[valid["oi"].idxmax()]
        return f'{float(row["strike"]):,.0f} (OI {float(row["oi"]):,.0f})'
    def change_leader(rows):
        if "change_oi" not in rows: return "डेटा उपलब्ध नहीं"
        valid=rows.dropna(subset=["change_oi"])
        if valid.empty: return "डेटा उपलब्ध नहीं"
        row=valid.loc[valid["change_oi"].abs().idxmax()]
        return f'{float(row["strike"]):,.0f} ({float(row["change_oi"]):+,.0f})'
    support_hint=oi_level(pe_rows)
    resistance_hint=oi_level(ce_rows)
    x1,x2=st.columns(2)
    x1.metric("Put side का सबसे बड़ा OI",support_hint)
    x2.metric("Call side का सबसे बड़ा OI",resistance_hint)
    x1,x2=st.columns(2)
    x1.metric("Put OI में सबसे बड़ा बदलाव",change_leader(pe_rows))
    x2.metric("Call OI में सबसे बड़ा बदलाव",change_leader(ce_rows))
    if pcr is not None:
        st.write(f"**PCR {pcr:.2f}:** इस snapshot में Put OI ÷ Call OI. 1 से ऊपर का मतलब returned strikes में Put OI ज्यादा; इससे अकेले तेजी/मंदी तय नहीं होती।")
    st.info("सरल पढ़ाई: Put side का बड़ा OI संभावित support क्षेत्र और Call side का बड़ा OI संभावित resistance क्षेत्र दिखा सकता है। बाजार इन स्तरों को तोड़ भी सकता है।")
    st.caption("ध्यान दें: ये गणना FYERS से अभी मिले strikes पर है; पूरे market की guarantee या trade call नहीं।")
    # Rolling in-session history: compare like-for-like returned contracts over a full 30-minute window.
    now=datetime.now(IST)
    contract_rows={}
    for _, row in chain.iterrows():
        symbol=str(row.get("symbol") or "") if pd.notna(row.get("symbol")) else ""
        if symbol:
            contract_rows[symbol]={"type":str(row.get("option_type","")).upper(),
                "strike":float(row["strike"]) if pd.notna(row.get("strike")) else None,
                "ltp":float(row["ltp"]) if pd.notna(row.get("ltp")) else None,
                "oi":float(row["oi"]) if pd.notna(row.get("oi")) else None}
    snap={"time":now,"spot":spot,"spot_change_pct":spot_change_pct,
          "call_oi":ce,"put_oi":pe,"contracts":contract_rows}
    if "nmg_signal_history" not in st.session_state: st.session_state.nmg_signal_history=[]
    st.session_state.nmg_signal_history.append(snap)
    st.session_state.nmg_signal_history=[x for x in st.session_state.nmg_signal_history if (now-x["time"]).total_seconds()<=3900][-75:]
    history=st.session_state.nmg_signal_history
    old=next((x for x in history if (now-x["time"]).total_seconds()>=1740),None)
    st.subheader("🕒 पिछला 30 मिनट • असली डेटा की तुलना")
    st.caption("FYERS snapshots • लगभग हर 60 सेकंड • 30 मिनट पूरे होने पर तुलना खुलेगी")
    if old is None:
        st.warning("30 मिनट की रिपोर्ट तैयार हो रही है। ऐप खुला रखें; कम-से-कम 30 मिनट पुराने और अभी के तुलनीय snapshots चाहिए।")
        st.info("इस दौरान spot और live option chain दिखते रहेंगे। पुराना डेटा उपलब्ध न होने पर सिस्टम कोई प्रतिशत या कारण नहीं गढ़ेगा।")
    else:
        report=compare_30m_snapshots(old,snap)
        spot_move=report["spot_move_pct"]
        put_add,call_add=report["put_oi_change"],report["call_oi_change"]
        put_pct,call_pct=report["put_oi_change_pct"],report["call_oi_change_pct"]
        ce_med,pe_med=report["ce_premium_median_pct"],report["pe_premium_median_pct"]
        premium_df=report["premium_changes"]
        st.caption(f"तुलना अवधि: {old['time']:%H:%M:%S} से {now:%H:%M:%S} IST • {report['common_contracts']} समान contracts")
        c1,c2,c3,c4=st.columns(4)
        c1.metric("NIFTY बदलाव",f"{spot_move:+.2f}%" if spot_move is not None else "N/A")
        c2.metric("Put OI बदलाव",f"{put_add:+,.0f}" if put_add is not None else "N/A",f"{put_pct:+.2f}%" if put_pct is not None else None)
        c3.metric("Call OI बदलाव",f"{call_add:+,.0f}" if call_add is not None else "N/A",f"{call_pct:+.2f}%" if call_pct is not None else None)
        c4.metric("PCR बदलाव",f"{report['new_pcr']:.3f}" if report['new_pcr'] is not None else "N/A",f"{report['pcr_change_pct']:+.2f}%" if report['pcr_change_pct'] is not None else None)
        c5,c6=st.columns(2)
        c5.metric("CE Premium median बदलाव",f"{ce_med:+.2f}%" if ce_med is not None else "N/A")
        c6.metric("PE Premium median बदलाव",f"{pe_med:+.2f}%" if pe_med is not None else "N/A")
        if premium_df.empty:
            st.warning("पुराने और नए snapshot में समान contract नहीं मिले; premium percentage उपलब्ध नहीं है।")
        else:
            st.markdown("**सबसे ज्यादा premium बढ़े/घटे contracts**")
            st.dataframe(premium_df.sort_values("Premium बदलाव %",ascending=False),use_container_width=True,hide_index=True)
        st.markdown("### आसान भाषा में पिछले 30 मिनट का नतीजा")
        st.subheader(report["signal"])
        st.write(report["reason"])
        st.write(f"**कितना बदला?** NIFTY {spot_move:+.2f}% • Put OI {put_pct:+.2f}% • Call OI {call_pct:+.2f}%." if spot_move is not None and put_pct is not None and call_pct is not None else "कुछ प्रतिशत गणना के लिए शुरुआती OI/spot शून्य या अनुपलब्ध था।")
        st.markdown("### अगले 30 मिनट का संभावित परिदृश्य")
        st.write("यदि अगली snapshots में यही price और OI confirmation बनी रहती है, तो "+("ऊपर की तरफ दबाव बने रहने की संभावना है।" if report["signal"]=="तेजी का झुकाव" else "नीचे की तरफ दबाव बने रहने की संभावना है।" if report["signal"]=="मंदी का झुकाव" else "दिशा स्पष्ट होने तक sideways/mixed चाल संभव है।"))
        st.caption("यह conditional scenario है, निश्चित भविष्यवाणी नहीं। अगले 30 मिनट के वास्तविक कारण केवल इस डेटा से सिद्ध नहीं होते; समाचार/घोषणा अलग से verify करनी होगी।")
        gemini_key = str(st.secrets.get('GEMINI_API_KEY', '')).strip()
        openai_key = str(st.secrets.get('OPENAI_API_KEY', '')).strip()
        if gemini_key or openai_key:
            window_key = int(now.timestamp() // 1800)
            if st.session_state.get('nmg_astra_30m_window') != window_key:
                evidence = {'start_ist':old['time'].isoformat(),'end_ist':now.isoformat(),'spot_start':old.get('spot'),'spot_now':snap.get('spot'),'comparison':{k:v for k,v in report.items() if k != 'premium_changes'},'largest_premium_changes':premium_df.head(8).to_dict('records') if not premium_df.empty else []}
                prompt = 'Explain this actual NIFTY option-chain 30-minute comparison in simple Hindi. Explain point and percentage move, CE/PE OI, PCR and premiums, evidence-based bias, conditional next-30-minute scenarios, invalidation and data gaps. Never invent news causes or guarantee returns. Data: ' + json.dumps(evidence,ensure_ascii=False,default=str)
                try:
                    if openai_key:
                        model = str(st.secrets.get('OPENAI_MODEL', '')).strip() or 'gpt-6.3-astra'
                        body = {'model':model,'instructions':'Cautious Indian derivatives analyst. Only infer from supplied data. Answer in simple Hindi; never fabricate prices, news or certainty.','input':prompt,'reasoning':{'effort':'high'},'max_output_tokens':1200,'store':False}
                        request = urllib.request.Request('https://api.openai.com/v1/responses',data=json.dumps(body).encode('utf-8'),headers={'Content-Type':'application/json','Authorization':'Bearer '+openai_key},method='POST')
                        with urllib.request.urlopen(request,timeout=90) as response: result=json.loads(response.read().decode('utf-8'))
                        st.session_state['nmg_astra_30m_text']=' '.join(part.get('text','') for item in result.get('output',[]) if item.get('type')=='message' for part in item.get('content',[]) if part.get('type')=='output_text').strip()
                    else:
                        st.session_state['nmg_astra_30m_text'] = ai(prompt, gemini_key)
                except Exception as exc:
                    st.session_state['nmg_astra_30m_text']='AI विश्लेषण उपलब्ध नहीं: '+str(exc)[:250]
                st.session_state['nmg_astra_30m_window']=window_key
            st.markdown('### AI की व्याख्या')
            st.markdown(st.session_state.get('nmg_astra_30m_text') or 'AI report अभी उपलब्ध नहीं है।')
        else:
            st.caption('AI auto-report के लिए Streamlit Secrets में GEMINI_API_KEY जोड़ें।')

    cols=[x for x in ["strike","option_type","symbol","ltp","ltp_change_pct","oi","change_oi","volume","bid_price","ask_price","previous_oi"] if x in chain.columns]
    st.dataframe(chain[cols].sort_values(["strike","option_type"]),use_container_width=True,hide_index=True)
    if not chain.empty and "symbol" in chain:
        contracts=chain["symbol"].dropna().astype(str).unique().tolist()
        if contracts:
            chosen=st.selectbox("Market depth contract (one at a time)",contracts,key="nmg_depth_symbol")
            if st.button("Selected contract का market depth लाओ",key="nmg_depth_fetch"):
                try:
                    client=__import__("fyers_apiv3").fyersModel.FyersModel(client_id=app_id,token=access_token,is_async=False,log_path="")
                    depth=client.depth(data={"symbol":chosen,"ohlcv_flag":"1"})
                    if isinstance(depth,dict) and depth.get("s")=="ok":
                        st.json(depth.get("d",depth))
                        st.caption("यह REST market-depth response है; 50-level TBT stream नहीं।")
                    else: st.error("Depth API response: "+str(depth)[:450])
                except Exception as exc: st.error("Depth fetch failed: "+str(exc)[:300])

def render(is_admin=False, shared_token="", shared_token_saved_at="", save_shared_token=None):
    if is_admin:
        st.markdown('<div class="nmg-hero"><div class="nmg-kicker">NMG • ADMIN RESEARCH</div><div class="nmg-hero-title">NIFTY OPTION CHAIN INTELLIGENCE</div><div class="nmg-hero-sub">OI • PCR • Volume • Bid/ask depth • Strike pressure • Research</div><div class="nmg-live-line">DATA-FIRST ANALYSIS • NO ORDER EXECUTION</div></div>',unsafe_allow_html=True)
    else:
        st.subheader("NIFTY Market Analysis")

    if is_admin:
        fyers_connection_panel(save_shared_token=save_shared_token, shared_token=shared_token)
        if shared_token_saved_at:
            st.caption("Shared FYERS token last saved: " + str(shared_token_saved_at) + " • Token value is hidden.")
        live_tab, predictor_tab = st.tabs(["📡 Live Option Chain (Admin)", "🧠 AI Premium Move Predictor"])
        with live_tab:
            if shared_token:
                app_id = str(st.secrets.get("FYERS_APP_ID", "")).strip()
                render_live_chain(shared_token, app_id)
            else:
                st.warning("Shared FYERS token database से नहीं मिला। ऊपर Connect / Reconnect FYERS से दोबारा जोड़ें।")
        with predictor_tab:
            if not shared_token:
                st.info("Predictor शुरू करने से पहले Admin FYERS token connect करें।")
            else:
                app_id = str(st.secrets.get("FYERS_APP_ID", "")).strip()
                try:
                    _, raw = fetch_live_fyers_chain(shared_token, app_id, 20)
                    opt_types = raw["option_type"].astype(str).str.upper()
                    spot_rows = raw[opt_types.eq("")]
                    spot = float(spot_rows.iloc[0]["ltp"]) if not spot_rows.empty and pd.notna(spot_rows.iloc[0].get("ltp")) else None
                    chain = raw[opt_types.isin(["CE","PE"])].copy()
                    from nmg_premium_predictor import render_premium_predictor
                    render_premium_predictor(chain, spot, is_admin=True)
                except Exception as exc:
                    st.error("AI Premium Move Predictor को live FYERS snapshot नहीं मिला: " + str(exc)[:350])
                    st.info("Live Option Chain tab में FYERS response जाँचें। Token invalid हो तो Reconnect करें।")
    else:
        if not shared_token:
            st.info("अभी live विश्लेषण उपलब्ध नहीं है। Admin connection ठीक होने के बाद Refresh करें।")
            return
        app_id = str(st.secrets.get("FYERS_APP_ID", "")).strip()
        try:
            _, raw = fetch_live_fyers_chain(shared_token, app_id, 20)
            opt_types = raw["option_type"].astype(str).str.upper()
            spot_rows = raw[opt_types.eq("")]
            spot = float(spot_rows.iloc[0]["ltp"]) if not spot_rows.empty and pd.notna(spot_rows.iloc[0].get("ltp")) else None
            chain = raw[opt_types.isin(["CE","PE"])].copy()
            from nmg_premium_predictor import render_premium_predictor
            render_premium_predictor(chain, spot, is_admin=False)
        except Exception as exc:
            st.warning("अभी live market data उपलब्ध नहीं है: " + str(exc)[:250])
