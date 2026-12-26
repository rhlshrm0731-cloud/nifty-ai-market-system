import json, urllib.request
from datetime import datetime, time
from zoneinfo import ZoneInfo
import pandas as pd
import streamlit as st
IST=ZoneInfo('Asia/Kolkata')

def _db(method, table, payload=None, query=''):
    base=str(st.secrets.get('SUPABASE_URL','')).rstrip('/')
    key=str(st.secrets.get('SUPABASE_SERVICE_ROLE_KEY',''))
    if not base or not key: raise RuntimeError('Supabase service credentials missing')
    url=base+'/rest/v1/'+table+(('?'+query) if query else '')
    body=json.dumps(payload,default=str).encode() if payload is not None else None
    headers={'apikey':key,'Authorization':'Bearer '+key,'Content-Type':'application/json','Prefer':'return=representation'}
    req=urllib.request.Request(url,data=body,headers=headers,method=method)
    with urllib.request.urlopen(req,timeout=15) as r:
        raw=r.read().decode(); return json.loads(raw) if raw else []

def render_premium_predictor(chain, spot, is_admin=False):
    now=datetime.now(IST)
    st.subheader('NIFTY Premium Predictor')
    if now.weekday()>=5 or not (time(9,15)<=now.time()<=time(15,30)):
        st.info('Market बंद है। अगला analysis market खुलने पर उपलब्ध होगा।'); return
    if is_admin:
        st.caption('Admin research view • prediction records और evaluation details')
    if st.button('इस समय का नया analysis चलाएँ',type='primary',key='nmg_premium_run'):
        d=chain.copy(); d['option_type']=d['option_type'].astype(str).str.upper()
        d=d[d.option_type.isin(['CE','PE']) & pd.to_numeric(d['ltp'],errors='coerce').gt(0)].copy()
        if spot is None or d.empty: st.error('Valid NIFTY spot/option quote नहीं मिला।')
        else:
            d['distance']=(pd.to_numeric(d['strike'])-float(spot)).abs()
            atm=float(d.loc[d.distance.idxmin(),'strike'])
            near=d[d.strike.between(atm-300,atm+300)].copy()
            for c in ['oi','volume','change_oi','bid_price','ask_price']:
                if c not in near: near[c]=0
                near[c]=pd.to_numeric(near[c],errors='coerce').fillna(0)
            ce=near[near.option_type.eq('CE')]; pe=near[near.option_type.eq('PE')]
            co=float(ce.oi.sum()); po=float(pe.oi.sum()); pcr=po/co if co else None
            cv=float(ce.volume.sum()); pv=float(pe.volume.sum()); cchg=float(ce.change_oi.sum()); pchg=float(pe.change_oi.sum())
            bull=(pchg>0 and cchg<=0) or (pcr is not None and pcr>1.15 and pv>cv*1.05)
            bear=(cchg>0 and pchg<=0) or (pcr is not None and pcr<0.85 and cv>pv*1.05)
            side='CE' if bull and not bear else ('PE' if bear and not bull else 'WAIT')
            if side=='WAIT':
                st.info('WAIT: OI और volume confluence साफ नहीं है।'); st.session_state['nmg_last_pred']={'side':'WAIT'}
            else:
                c=near[near.option_type.eq(side)].copy()
                c['spread_pct']=((c.ask_price-c.bid_price)/c.ltp*100).where(c.bid_price.gt(0),999)
                c=c[(c.spread_pct<=2.5)&(c.ltp>=10)].copy()
                if c.empty: st.info('WAIT: उचित liquidity और tight spread वाला contract नहीं मिला।')
                else:
                    c['distance']=(c.strike-atm).abs(); row=c.sort_values(['distance','spread_pct']).iloc[0]
                    premium=float(row.ltp); sym=str(row.get('symbol',''))
                    pred={'side':side,'symbol':sym,'strike':float(row.strike),'start_premium':premium,'created_at':now.isoformat(),'pcr':pcr,'ce_oi_change':cchg,'pe_oi_change':pchg,'ce_volume':cv,'pe_volume':pv}
                    st.session_state['nmg_last_pred']=pred
                    payload={'created_at':now.isoformat(),'market_date':now.date().isoformat(),'symbol':sym,'option_type':side,'strike':float(row.strike),'start_premium':premium,'nifty_spot':float(spot),'horizon_minutes':[10,15],'target_10m_low':round(premium*1.30,2),'target_10m_high':round(premium*1.40,2),'target_15m_low':round(premium*1.30,2),'target_15m_high':round(premium*1.40,2),'feature_snapshot':pred,'rationale':'Option-chain OI/PCR/volume confluence; breakout confirmation must be checked separately.','model_version':'nmg-rule-v1','status':'pending'}
                    try:
                        saved=_db('POST','nmg_option_predictions',payload)
                        st.success('Prediction permanent history में save हो गया।')
                        if saved: st.session_state['nmg_last_pred_id']=saved[0].get('id')
                    except Exception as e:
                        if is_admin: st.warning('Prediction save error: '+str(e)[:180])
                        else: st.warning('अभी analysis save नहीं हो पाया।')
    pred=st.session_state.get('nmg_last_pred')
    if pred and pred.get('side') in ('CE','PE'):
        a,b,c=st.columns(3); a.metric('Side',pred['side']); b.metric('Strike',str(pred['strike'])); c.metric('Start Premium','₹%.2f'%pred['start_premium'])
        st.write('10 मिनट लक्ष्य: ₹%.2f–₹%.2f'%(pred['start_premium']*1.30,pred['start_premium']*1.40))
        st.write('15 मिनट लक्ष्य: ₹%.2f–₹%.2f'%(pred['start_premium']*1.30,pred['start_premium']*1.40))
        if is_admin: st.caption('PCR: %s | CE OI change: %s | PE OI change: %s'%(pred.get('pcr'),pred.get('ce_oi_change'),pred.get('pe_oi_change')))
    if not is_admin:
        st.caption('संकेत केवल संभावित दिशा है; ट्रेड से पहले अपना जोखिम जाँचें।')
        return
    st.divider(); st.subheader('Saved Prediction History')
    try:
        rows=_db('GET','nmg_option_predictions',query='select=id,created_at,symbol,option_type,strike,start_premium,status&order=created_at.desc&limit=50')
        if rows:
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
            eval_query = 'select=prediction_id,horizon_minutes,evaluated_at,actual_premium,actual_change_pct,target_hit,direction_correct,data_status,notes&order=evaluated_at.desc&limit=200'
            evaluations = _db('GET', 'nmg_option_prediction_evaluations', query=eval_query)
            if evaluations:
                ids = {str(x.get('id')) for x in rows}
                eval_df = pd.DataFrame(evaluations)
                eval_df = eval_df[eval_df['prediction_id'].astype(str).isin(ids)]
                st.divider()
                st.subheader('Prediction Evaluation • 10m / 15m')
                if not eval_df.empty:
                    st.dataframe(eval_df.drop(columns=['prediction_id']), use_container_width=True, hide_index=True)
                    valid = eval_df[eval_df['data_status'].astype(str).str.startswith('verified')]
                    if not valid.empty:
                        a, b, c = st.columns(3)
                        a.metric('Verified checkpoints', str(len(valid)))
                        b.metric('Positive premium moves', str(int((pd.to_numeric(valid['actual_change_pct'], errors='coerce') > 0).sum())))
                        c.metric('30–40% checkpoint range', str(int(valid['target_hit'].fillna(False).astype(bool).sum())))
                        st.caption('ये आँकड़े उपलब्ध checkpoint quotes पर आधारित हैं; पूरे 10/15 मिनट में target touch होने का दावा नहीं करते।')
                else:
                    st.caption('इन recent predictions के evaluation checkpoints अभी उपलब्ध नहीं हैं।')
            else:
                st.caption('Evaluation checkpoints अभी रिकॉर्ड नहीं हुए हैं।')
        else:
            st.caption('अभी prediction history खाली है।')
    except Exception as e:
        st.warning('History/evaluation tables उपलब्ध नहीं हैं। Supabase SQL schema लागू करें और secrets जाँचें। ' + str(e)[:180])