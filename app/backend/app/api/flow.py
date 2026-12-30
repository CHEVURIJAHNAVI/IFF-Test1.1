"""Receipt-scoped, as-of product genealogy. Quantities are root equivalents."""
from collections import defaultdict
from contextlib import closing
from fastapi import Depends, HTTPException
from app.api.pricing import router, authorize, records, _fx_factor
from app.auth.rbac import ActorContext, get_actor_context
from app.db.state2_db import get_db_connection, DEFAULT_DB_PATH


@router.get("/flow/trace")
def trace(period: str, country: str, currency: str = 'USD', batch: str = '',
          search: str = '', actor: ActorContext = Depends(get_actor_context)):
    authorize(actor, period)
    with closing(get_db_connection()) as db:
        return investigate(db, period, country, currency, batch, search, actor.period_from)


def investigate(db, period, country, currency, batch, search, start):
    def read(sql, *args):
        return records(db, sql, *args)

    end = read("SELECT date(? || '-01','+1 month','-1 day') d", period)[0]['d']
    if not end:
        raise HTTPException(422, 'Invalid period')
    since = (start or '0001-01') + '-01'
    sites = {r['plant_id']: r for r in read('SELECT * FROM D16_organization_master')}
    names = {r['ipc']: r for r in read('SELECT * FROM D15_material_plant_master WHERE valid_from<=? AND valid_to>?', end, end)}
    def name(i):
        return names.get(i, {}).get('material_description', i)

    movements = defaultdict(list)
    shipments = defaultdict(list)
    parents = defaultdict(set)
    uses = defaultdict(list)
    inputs = defaultdict(list)
    hits = set()
    term = search.strip().lower()
    def index(k, row):
        if term and term in ' '.join(map(str, row.values())).lower():
            hits.add(k)

    for m in read('SELECT * FROM D22_inventory_movement WHERE posting_date BETWEEN ? AND ?', since, end):
        k = m['batch_id']
        movements[k].append(m)
        index(k, dict(m, material=name(m['ipc'])))
        if m['movement_type']=='RECEIPT' and m['shipment_id']:
            shipments[m['shipment_id']].append(k)
    for k, ms in movements.items():
        for m in ms:
            if m['movement_type']=='TRANSFER_OUT':
                for target in shipments[m['shipment_id']]:
                    parents[target].add(k)
    for o in read('SELECT * FROM D03_process_order_component WHERE substr(finish_ts,1,10) BETWEEN ? AND ?', since,end):
        src, dst = o['input_batch_id'], o['output_batch_id']
        parents[dst].add(src)
        uses[src].append(o)
        inputs[dst].append(o)
        index(dst,o)
    sales = defaultdict(list)
    for s in read("SELECT * FROM D20_sales_billing_line WHERE billing_date BETWEEN ? AND ? AND is_intercompany='false'",since,end):
        sales[s['batch_id']].append(s)
        index(s['batch_id'],s)
    receipts = {}
    for r in read("""SELECT p.*,i.billing_id,i.seller_entity,i.buyer_entity,i.seller_plant,
            v.previous_markup,v.current_markup,v.policy_id,v.approval_status
            FROM D04_purchase_price_history p LEFT JOIN D13_intercompany_bill_line i
            ON i.po_id=p.po_id AND i.line_no=p.line_no AND i.ipc=p.ipc
            LEFT JOIN D12_tp_markup_version v ON v.markup_version_id=p.markup_version_id
            WHERE p.receipt_date BETWEEN ? AND ? ORDER BY p.receipt_date DESC""", since,end):
        receipts[r['batch_id']] = r
        index(r['batch_id'],r)
    matched = hits.copy()
    pending = list(hits)
    while pending:
        more = parents[pending.pop()] - hits
        pending.extend(more)
        hits.update(more)
    def eligible(k):
        r = receipts[k]
        return (not term or k in hits) and (country in ('','ALL','*') or country in sites.get(r['buyer_plant'],{}).values()
            or country in sites.get(r['seller_plant'],{}).values() or term)
    # Keep the matched output on each upstream route so selecting a receipt
    # opens the exact product/order that led to it.
    targets = {k:k for k in matched}
    frontier = list(matched)
    while frontier:
        k = frontier.pop()
        for parent in parents[k]:
            if parent not in targets:
                targets[parent] = targets[k]
                frontier.append(parent)
    choices = [k for k in receipts if eligible(k)]
    choices.sort(key=lambda k:(not bool(receipts[k]['policy_id']),not any(o['finish_ts'].startswith(period) for o in uses[k]),receipts[k]['ipc']))
    options = [dict(batch=k, ipc=receipts[k]['ipc'], material=name(receipts[k]['ipc']), date=receipts[k]['receipt_date'],
                    target=targets.get(k), plant=receipts[k]['buyer_plant'], used=bool(uses[k])) for k in choices]
    if term and not batch:
        return dict(options=options)
    if not batch:
        batch = next(iter(choices), '')
    if batch not in receipts:
        raise HTTPException(404,'No matching receipt. Search another batch or reporting period.')
    root = receipts[batch]
    ipc = root['ipc']
    delta = None
    if all(root[x] is not None for x in ('current_markup','previous_markup','underlying_cost_per_kg')) and root['uom']=='KG':
        delta = round(root['underlying_cost_per_kg']*(root['current_markup']-root['previous_markup']),8)
        if root['currency']=='USD':
            delta *= float(_fx_factor(currency,period,DEFAULT_DB_PATH)[1])
        else:
            currency = root['currency']

    stock = defaultdict(list)
    for s in read('SELECT * FROM D08_stock_on_hand WHERE period=?',period):
        stock[s['batch_id']].append(s)
    git = {s['shipment_id']:s for s in read("SELECT * FROM D09_goods_in_transit WHERE period=? AND status='IN_TRANSIT'",period)}
    nodes, links, gaps, evidence = {}, {}, set(), []
    totals = dict(raw=0, unsold=0, sold=0, transit=0)
    products = set()
    def node(i, plant, affected=True):
        key = i+'@'+plant
        n = nodes.setdefault(key,dict(id=key,ipc=i,plant=plant,name=name(i),kind=names.get(i,{}).get('material_type','Sale'),
                                      affected=False,site=sites.get(plant),batches=[]))
        n['affected'] |= affected
        return key

    def link(a,b,active=True):
        links[a,b] = active or links.get((a,b),False)

    def walk(k, amount, path, prev=None):
        positive = [m for m in movements[k] if m['signed_qty']>0]
        if k in path or len(positive)!=1:
            gaps.add('Missing or ambiguous output · '+k)
            return
        m = positive[0]
        i,plant = m['ipc'],m['plant_id']
        key = node(i,plant)
        if prev:
            link(prev,key)
        if k not in nodes[key]['batches']:
            nodes[key]['batches'].append(k)
        if names.get(i,{}).get('material_type')=='FG':
            products.add((i,plant))
        qty = m['signed_qty']
        fraction = amount/qty
        facts = dict(batch=k,node=key,quantity=qty,equivalent=amount,movements=movements[k],orders=inputs[k],
                     sales=sales[k],stock=stock[k],receipt=receipts.get(k),transit=[])
        evidence.append(facts)
        for o in inputs[k]:
            other = node(o['component_ipc'],o['plant_id'],False)
            if o['input_batch_id'] not in nodes[other]['batches']:
                nodes[other]['batches'].append(o['input_batch_id'])
            link(other,key,False)
            if not movements[o['input_batch_id']]:
                gaps.add('Missing input batch · '+o['order_id'])
        transfers = [x for x in movements[k] if x['movement_type']=='TRANSFER_OUT']
        balance = sum(s['qty'] for s in stock[k])
        sold = sum(s['qty'] for s in sales[k])
        assigned = balance+sold+sum(o['actual_qty'] for o in uses[k])-sum(x['signed_qty'] for x in transfers)
        if abs(assigned-qty)>1e-5:
            gaps.add('Unbalanced batch · '+k)
        if assigned>qty+1e-5 or m['uom']!='KG' or amount>qty+1e-5:
            gaps.add('Check quantity or unit · '+k)
            return
        totals['raw' if k==batch else 'unsold'] += balance*fraction
        totals['sold'] += sold*fraction
        for s in sales[k]:
            dest = node('External sale · '+s['destination_country'],plant)
            link(key,dest)
        for o in uses[k]:
            walk(o['output_batch_id'],fraction*o['actual_qty'],path|{k},key)
        for x in transfers:
            sid = x['shipment_id']
            part = -x['signed_qty']*fraction
            if len(shipments[sid])==1:
                walk(shipments[sid][0],part,path|{k},key)
            elif sid in git and abs(git[sid]['qty']+x['signed_qty'])<1e-5:
                totals['transit'] += part
                facts['transit'].append(git[sid])
            else:
                gaps.add('Missing transfer receipt · '+sid)
    walk(batch,root['qty'],set())
    totals['gap'] = max(0,round(root['qty']-sum(totals.values()),8))
    if delta is None:
        gaps.add('Missing comparable policy or cost basis · '+batch)
    if not root['billing_id'] and root['seller_entity']:
        gaps.add('Missing intercompany invoice · '+batch)
    if root['approval_status']!='APPROVED':
        gaps.add('Check pricing policy approval · '+batch)
    if root['markup_version_id'] and not root['billing_id']:
        gaps.add('Missing intercompany invoice · '+batch)
    edges = defaultdict(list)
    costs = {}
    for e in read("SELECT * FROM D06_bom_edge WHERE status='APPROVED' AND valid_from<=? AND valid_to>? ORDER BY alternative,line_no",end,end):
        edges[e['parent_ipc'],e['plant_id']].append(e)
    for c in read('SELECT * FROM D05_cost_estimate_component WHERE valid_from<=? AND valid_to>?',end,end):
        costs[c['parent_ipc'],c['plant_id'],c['component_ipc']] = c
    def tree(i,p,alt,path,scale,lines):
        if i in path:
            gaps.add('Circular BOM · '+i)
            return
        candidates = edges.get((i,p),[])
        if not candidates:
            sites_found = [site for parent,site in edges if parent==i and i+'@'+site in nodes]
            if len(sites_found)==1:
                p=sites_found[0]
                candidates=edges[i,p]
        if not candidates:
            if names.get(i,{}).get('material_type')!='RM':
                gaps.add('Missing BOM or plant mapping · '+i)
            return
        chosen = alt if any(e['alternative']==alt for e in candidates) else candidates[0]['alternative']
        for e in candidates:
            if e['alternative']!=chosen:
                continue
            child=e['child_ipc']
            denom=e['parent_batch_qty']*e['yield_fraction']
            if denom<=0 or e['parent_uom']!='KG' or e['child_uom']!='KG':
                gaps.add('Check BOM conversion · '+e['bom_id'])
                continue
            rate=e['child_qty']*(1+e['scrap_fraction'])/denom
            lines.append(dict(e,name=name(child),depth=len(path)+1,rate=rate,quantity=scale*rate,
                              cost=costs.get((i,p,child))))
            tree(child,p,alt,path+[i],scale*rate,lines)
    boms=[]
    for i,p in sorted(products):
        for alt in sorted({e['alternative'] for pair,es in edges.items() if pair[0]+'@'+pair[1] in nodes for e in es} or {'A'}):
            lines=[]
            tree(i,p,alt,[],1,lines)
            if lines and not any(l['child_ipc']==ipc for l in lines):
                gaps.add('Root component absent from BOM · '+i)
            if not any(t['ipc']==i and t['plant']==p and t['lines']==lines for t in boms):
                boms.append(dict(ipc=i,plant=p,name=name(i),alternative=alt,lines=lines))
    return dict(root=root,material=name(ipc),delta=delta,currency=currency,nodes=list(nodes.values()),
                links=[[a,b,v] for (a,b),v in links.items()],gaps=sorted(gaps),totals=totals,
                evidence=evidence,boms=boms,options=options[:100],date=end)
