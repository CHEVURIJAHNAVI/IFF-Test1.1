from fastapi.testclient import TestClient
from app.main import app
from app.db.state2_db import get_db_connection,DEFAULT_DB_PATH
assert DEFAULT_DB_PATH.name=='desk-test.db'
with TestClient(app,raise_server_exceptions=True) as c:
 def login(user):
    r=c.post('/api/v1/auth/demo-login',json={'user_id':user})
    return {'Authorization':'Bearer '+r.json()['session_token']}
 a=login('analyst.finance')
 h=login('review.finance')
 base='/api/v1/desk'
 period='2025-12'
 def read():
    r=c.get(base+'?period='+period+'&country=ID&ipc=DEMO-RM-001',headers=a)
    assert r.status_code==200,r.text[:200]
    return r.json()
 d=read()
 print('desk',[(k,len(v)) for k,v in d.items() if isinstance(v,list)])
 def post(kind,subject,headers=a,status=200,payload={}):
    r=c.post(base,headers=headers,json=dict(period=period,kind=kind,subject=subject,note='test evidence',payload=payload))
    print(kind,r.status_code,r.text[:105])
    assert r.status_code==status
    return r.json()
 for kind,inputs in [('SCENARIO',{'tp_shock_pct':5,'demand_multiplier':1.1}),('ROUTE',{'demand_scale':1.1})]:
    event=post(kind,'Test',payload=inputs)
    out=c.get(base+'/'+str(event['id']),headers=a).json()
    assert out['result'] and out['inputs']['period']==period
    print(kind,list(out['result'])[:15])
 def calculate():
    r=c.post('/api/v1/close/runs',headers=a,json=dict(period=period,run_mode='FINAL',decomposition_mode='cost_first',variance_basis='actual_qty',inventory_method='FIFO',sync=True))
    assert r.status_code==200,r.text[:180]
    return r.json()['run_id']
 def sql(q):
    db=get_db_connection()
    db.execute(q)
    db.commit()
    db.close()
 run=calculate()
 post('SUBMIT',run,status=409)
 sql("UPDATE audit_exceptions SET status='RESOLVED' WHERE severity='CRITICAL'")
 post('SUBMIT',run)
 post('RETURN',run,a,403)
 post('RETURN',run,h)
 post('SUBMIT',run,status=409)
 run=calculate()
 post('SUBMIT',run)
 url='/api/v1/close/runs/'+run+'/approve'
 assert c.post(url,headers=a).status_code==403
 assert c.post(url,headers=h).status_code==200
 assert c.post(url,headers=h).status_code==409
 post('HANDOVER',run)
 post('ACKNOWLEDGE',run,a,403)
 post('ACKNOWLEDGE',run,h)
 assert len(c.get('/api/v1/reports/catalog?period='+period+'&run_id='+run,headers=a).json()['reports'])==7
 assert c.get('/api/v1/reports/export?fmt=xlsx_suite&period='+period+'&run_id='+run,headers=a).content.startswith(b'PK')
 run=calculate()
 sql("UPDATE D10_mfr13_snapshot SET amount=amount+1 WHERE period='2025-12'")
 post('SUBMIT',run,status=409)
 from app.api.desk import check_mfr
 r=c.post('/api/v1/inventory-workspace/runs',headers=a,json={'period':period,'country':'ID','currency':'USD'})
 print('inventory',r.status_code,r.text[:120])
 assert r.status_code==200
 check_mfr()
 sql("UPDATE D10_mfr13_snapshot SET amount=amount+2 WHERE period='2025-12'")
 check_mfr()
 assert any(e['kind']=='MFR_REFRESH' for e in read()['events'])
 r=c.post('/api/v1/workflows/handoff',headers=a,json=dict(workflow_type='PRICING_CORRECTION',target_role='Transfer Pricing / Tax Specialist',title='Review policy',period=period,material_id='DEMO-RM-001',summary='Check supporting version'))
 print('handoff',r.status_code)
 assert r.status_code==200
 assert any(x['workflow_type']=='PRICING_CORRECTION' for x in c.get('/api/v1/workflows/items?period='+period,headers=a).json()['items'])
 print("PASS")

