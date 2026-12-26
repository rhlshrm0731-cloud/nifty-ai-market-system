import json, os, urllib.request, urllib.parse
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from fyers_apiv3 import fyersModel
IST=ZoneInfo('Asia/Kolkata')
def req(url,key,method='GET',payload=None):
    body=json.dumps(payload).encode() if payload is not None else None
    headers={'apikey':key,'Authorization':'Bearer '+key,'Content-Type':'application/json','Prefer':'return=representation'}
    r=urllib.request.Request(url,data=body,headers=headers,method=method)
    with urllib.request.urlopen(r,timeout=20) as x:
        raw=x.read().decode(); return json.loads(raw) if raw else []
def main():
    base=os.environ['SUPABASE_URL'].rstrip('/'); key=os.environ['SUPABASE_SERVICE_ROLE_KEY']
    admin=os.environ.get('NMG_ADMIN_EMAIL','rsgour2323@gmail.com').lower(); app=os.environ['FYERS_APP_ID']
    users=req(base+'/auth/v1/admin/users?page=1&per_page=100',key)
    user=next((u for u in users.get('users',[]) if u.get('email','').lower()==admin),None)
    token=((user or {}).get('app_metadata') or {}).get('nmg_fyers_access_token')
    if not token: raise RuntimeError('Admin shared FYERS token unavailable/expired; reconnect FYERS in NMG.')
    client=fyersModel.FyersModel(client_id=app,token=token,is_async=False,log_path='')
    now=datetime.now(timezone.utc)
    q=urllib.parse.urlencode({'select':'id,created_at,symbol,option_type,start_premium,status','status':'eq.pending','order':'created_at.asc','limit':'200'})
    rows=req(base+'/rest/v1/nmg_option_predictions?'+q,key)
    for p in rows:
        created=datetime.fromisoformat(p['created_at'].replace('Z','+00:00'))
        age=(now-created).total_seconds()/60
        due=[h for h in (10,15) if age>=h]
        if not due: continue
        symbol=p['symbol']
        try:
            quote=client.quotes(data={'symbols':symbol})
            item=(quote.get('d') or [{}])[0].get('v') or {}
            actual=float(item.get('lp'))
            if actual<=0: raise ValueError('Invalid quote')
            start=float(p['start_premium']); change=(actual/start-1)*100
            for h in due:
                exists=req(base+'/rest/v1/nmg_option_prediction_evaluations?select=id&prediction_id=eq.'+p['id']+'&horizon_minutes=eq.'+str(h),key)
                if exists: continue
                target_hit=30<=change<=40
                payload={'prediction_id':p['id'],'horizon_minutes':h,'evaluated_at':now.isoformat(),'actual_premium':actual,'actual_change_pct':round(change,4),'target_hit':target_hit,'direction_correct':change>0,'data_status':'verified_quote','notes':'Single endpoint quote; scheduler timestamp may be delayed.'}
                req(base+'/rest/v1/nmg_option_prediction_evaluations',key,'POST',payload)
            checks=req(base+'/rest/v1/nmg_option_prediction_evaluations?select=horizon_minutes&prediction_id=eq.'+p['id'],key)
            if {x['horizon_minutes'] for x in checks}>={10,15}:
                req(base+'/rest/v1/nmg_option_predictions?id=eq.'+p['id'],key,'PATCH',{'status':'evaluated'})
        except Exception as e:
            print('Evaluation unavailable for',p['id'],str(e)[:200])
    print('Evaluator finished at',now.isoformat())
if __name__=='__main__': main()