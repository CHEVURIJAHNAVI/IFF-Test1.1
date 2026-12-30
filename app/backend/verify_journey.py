from fastapi.testclient import TestClient
from app.main import app

with TestClient(app) as client:
    assert client.get('/').status_code == 200
    for user in ['analyst.finance','review.finance']:
        auth = client.post('/api/v1/auth/demo-login', json={'user_id':user}).json()
        headers = {'Authorization':'Bearer '+auth['session_token']}
        pages = {p['page_id'] for p in auth['actor']['navigation']}
        assert {'overview','impact','close','forecast','optimization'} <= pages
        assert ('financial.normalization.approve' in auth['actor']['permissions']) == (user=='review.finance')
        response = client.get('/api/v1/finance/receipts?period=2025-12&country=ID',headers=headers)
        assert response.status_code == 200
        rows = response.json()
        assert rows and all(row['buyer_entity']=='DEMO-E-ID' and row['current_markup']>row['previous_markup'] for row in rows)
        print(user,len(pages),'destinations,',len(rows),'receipts')

