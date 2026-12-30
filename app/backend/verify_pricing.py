from fastapi.testclient import TestClient
from app.main import app
from app.db.state2_db import DEFAULT_DB_PATH
assert DEFAULT_DB_PATH.name=='tp-test.db'
with TestClient(app) as c:
 def login(user):
    x=c.post('/api/v1/auth/demo-login',json={'user_id':user}).json()
    return {'Authorization':'Bearer '+x['session_token']}
 a=login('analyst.finance')
 h=login('review.finance')
 for period in ['2025-12','2025-07']:
    base='/api/v1/desk/pricing/'
    q='?period='+period+'&country=ID'
    rows=c.get(base+'records'+q,headers=a).json()
    print(period,len(rows),sum(r['new'] for r in rows),sum(r['active'] and r['historical'] for r in rows))
    print(rows[0]['checks'],rows[0]['before'],rows[0]['after'],rows[0]['policy'])
    assert all(r['buyer_entity']=='DEMO-E-ID' for r in rows)
    r=next(r for r in rows if r['current'] and all(r['checks']))
    url=base+'review/'+r['key']+q
    assert c.post(url,headers=h).status_code==403
    assert c.post(url,headers=a).status_code==200
    assert any(x['key']==r['key'] and x['reviewed'] for x in c.get(base+'records'+q,headers=a).json())
 body=dict(period=period,country='ID',material_id=r['ipc'],title='Review pricing',workflow_type='PRICING_CORRECTION',target_role='Transfer Pricing / Tax Specialist',summary='Check invoice '+r['billing_id'])
 req=c.post('/api/v1/workflows/handoff',headers=a,json=body).json()
 print('request',list(req))
 wid=req['workflow_id']
 res=c.post('/api/v1/workflows/items/'+wid+'/act',headers=a,json={'action':'COMMENT','comment':'Evidence reference 42'})
 print(res.status_code)
 inbox=c.get('/api/v1/workflows/items?period='+period,headers=a).json()['items']
 assert any('Evidence reference 42' in str(x['comments']) for x in inbox if x['workflow_id']==wid)
 print('PASS')
