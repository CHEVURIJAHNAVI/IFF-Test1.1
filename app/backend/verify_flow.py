from fastapi.testclient import TestClient
from app.main import app
from app.db.state2_db import DEFAULT_DB_PATH
assert DEFAULT_DB_PATH.name=='flow-test.db'
with TestClient(app) as c:
 def login(user):
    x=c.post('/api/v1/auth/demo-login',json={'user_id':user}).json()
    return {'Authorization':'Bearer '+x['session_token']}
 a=login('analyst.finance')
 base='/api/v1/desk/flow/trace?period=2025-12&country=ID'
 def fetch(args=''):
    res=c.get(base+args,headers=a)
    assert res.status_code==200,res.text[:300]
    return res.json()
 x=fetch()
 print(x['root']['batch_id'],x['totals'],x['gaps'],len(x['boms']))
 assert abs(sum(x['totals'].values())-x['root']['qty'])<1e-6
 assert x['delta']==20
 assert all(any(l['child_ipc']=='DEMO-RM-001' and abs(l['quantity']-.21)<1e-6 for l in b['lines']) for b in x['boms'] if b['alternative']=='A')
 for term in ['DEMO-ORD-0001754','DEMO-FG-001','DEMO-IC-0002696','DEMO-RM-001']:
    assert any(o['batch']==x['root']['batch_id'] for o in fetch('&search='+term)['options']),term
 assert fetch('&batch=DEMO-B-0006972')['totals']['raw']==26.58
 ref='Flow ref DEMO-B-0006352|1|0|2|DEMO-SEMI-001@DEMO-P-ID1|false'
 res=c.post('/api/v1/exceptions',headers=a,json=dict(period='2025-12',category='OTHER',severity='HIGH',owner_role='ROLE-REVIEW',title='Review batch',detail='Check component\n'+ref))
 print(res.status_code,res.text[:300])
 assert any(ref in i['detail'] for i in c.get('/api/v1/exceptions?period=2025-12',headers=a).json())
 eid=res.json()['exception_id']
 h=login('review.finance')
 res=c.post('/api/v1/exceptions/'+eid+'/resolve',headers=h,json={'resolution_note':'Validated order and input evidence'})
 assert res.status_code==200,res.text
 assert any(ref in i['detail'] and i['status']=='RESOLVED' for i in c.get('/api/v1/exceptions?period=2025-12',headers=a).json())
 print('passed')
