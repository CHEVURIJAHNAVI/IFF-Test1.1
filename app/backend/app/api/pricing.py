"""Transfer pricing workspace, using invoice and physical batch evidence."""
from collections import defaultdict
from contextlib import closing
from decimal import Decimal
import hashlib
import json

from fastapi import Depends, HTTPException, Query
from app.api.desk import router, authorize, setup, records
from app.auth.rbac import ActorContext, get_actor_context
from app.db.state2_db import get_db_connection, DEFAULT_DB_PATH
from app.domains.master.service import resolve_tp_rule_precedence
from app.domains.reporting.report_suite import _fx_factor

def rows_for(db, period, country, currency, actor):
    setup(db)
    factor = _fx_factor(currency,period,DEFAULT_DB_PATH)[1]
    policies=records(db,"""SELECT markup_version_id rule_id,0 precedence_level,ipc material_id,
        pricing_group material_group,sales_org,seller_entity supplying_entity,buyer_entity receiving_entity,
        current_markup markup_pct,valid_from effective_from,valid_to effective_to,approval_status,'D12' rule_source
        FROM D12_tp_markup_version UNION ALL
        SELECT rule_id,precedence_level,material_id,material_group,'',supplying_entity,receiving_entity,
        markup_pct,effective_from,effective_to,approval_status,'CANONICAL' FROM canonical_tp_rules""")
    bills=records(db,"""SELECT i.ipc,i.seller_entity,i.buyer_entity,i.billing_id,i.billing_date,i.period,
        i.pricing_group,i.sales_org,i.buyer_plant,i.markup_version_id,i.currency,i.unit_price,i.price_unit,
        i.uom,p.batch_id,p.underlying_cost_per_kg,p.po_id,v.current_markup,v.previous_markup,
        v.valid_from,v.valid_to,v.approval_status,v.policy_id,v.pricing_group policy_group,v.sales_org policy_org,
        v.seller_entity policy_seller,v.buyer_entity policy_buyer,v.ipc policy_ipc,
        (SELECT material_description FROM D15_material_plant_master a WHERE a.ipc=i.ipc AND
         a.plant_id=i.buyer_plant ORDER BY valid_from DESC LIMIT 1) material
        FROM D13_intercompany_bill_line i LEFT JOIN D04_purchase_price_history p
        ON p.po_id=i.po_id AND p.ipc=i.ipc AND p.line_no=i.line_no
        LEFT JOIN D12_tp_markup_version v ON v.markup_version_id=i.markup_version_id
        WHERE i.period<=? AND (?='ALL' OR i.buyer_entity='DEMO-E-'||?)
        ORDER BY i.billing_date,i.billing_id""",period,country,country)
    stock=defaultdict(list)
    for r in records(db,"""SELECT DISTINCT m.markup_version_id,a.batch_id,a.plant_id,a.qty,a.uom
        FROM D08_stock_on_hand a JOIN D22_inventory_movement m USING(ipc,batch_id,plant_id)
        WHERE a.period=? AND a.qty>0 AND m.movement_type='RECEIPT' AND m.period<=?""",period,period):
        stock[r['markup_version_id']].append(r)
    orders=defaultdict(set)
    sold=defaultdict(set)
    for r in records(db,"""SELECT DISTINCT m.markup_version_id,a.order_id,substr(a.finish_ts,1,7) produced,
        s.billing_id FROM D22_inventory_movement m JOIN D03_process_order_component a
        ON a.input_batch_id=m.batch_id AND a.component_ipc=m.ipc
        LEFT JOIN D03_process_order_component b ON b.input_batch_id=a.output_batch_id AND b.component_ipc=a.output_ipc
        LEFT JOIN D20_sales_billing_line s ON s.batch_id=coalesce(b.output_batch_id,a.output_batch_id)
        AND s.period=? AND s.is_intercompany='false'
        WHERE m.movement_type='RECEIPT' AND m.period<=? AND (substr(a.finish_ts,1,7)=? OR s.billing_id IS NOT NULL)""",period,period,period):
        if r['produced']==period:
            orders[r['markup_version_id']].add(r['order_id'])
        if r['billing_id']:
            sold[r['markup_version_id']].add(r['billing_id'])
    reviewed={r[0] for r in db.execute("SELECT subject FROM desk_events WHERE actor=? AND period=? AND kind='TP_REVIEW'",(actor.user_id,period))}
    groups=defaultdict(list)
    for r in bills:
        groups[tuple(r[k] for k in ('ipc','seller_entity','buyer_entity','currency','uom','sales_org','pricing_group'))].append(r)
    out=[]
    for lane in groups.values():
        seen=set()
        for i in range(len(lane)-1,-1,-1):
            r=lane[i]
            version=r['markup_version_id']
            if version in seen: continue
            seen.add(version)
            earlier=next((x for x in reversed(lane[:i]) if x['period']<r['period']),None)
            old=next((x for x in reversed(lane[:i]) if x['markup_version_id']!=version),None)
            current=r['period']==period
            changed=r['previous_markup']!=r['current_markup']
            active=bool(stock[version] or orders[version] or sold[version])
            historical=bool(changed and r['valid_from'] and r['valid_from'][:7]<period)
            if not current and not historical: continue
            def price(x):
                if not x or not x['price_unit']: return None
                return Decimal(str(x['unit_price']))/Decimal(str(x['price_unit']))
            prior=old if changed and old and price(earlier)==price(r) else earlier
            rate=factor if r['currency']=='USD' else Decimal(1)
            def split(x):
                if price(x) is None: return None
                total=price(x)*rate
                base=Decimal(str(x['underlying_cost_per_kg']))*rate if x['underlying_cost_per_kg'] is not None and x['uom']=='KG' else None
                return dict(total=str(total),base=str(base) if base is not None else None,
                            premium=str(total-base) if base is not None else None,date=x['billing_date'],invoice=x['billing_id'])
            resolution=resolve_tp_rule_precedence(material_id=r['ipc'],material_group=r['pricing_group'],
                supplying_entity=r['seller_entity'],receiving_entity=r['buyer_entity'],as_of_date=r['billing_date'],
                sales_org=r['sales_org'],candidates=policies)
            rule=resolution.get('selected_rule') or {}
            checks=[bool(r['material'] and r['ipc']==r['policy_ipc'] and r['seller_entity']==r['policy_seller'] and r['buyer_entity']==r['policy_buyer']),
                    bool(r['pricing_group'] and r['sales_org'] and r['policy_group']==r['pricing_group'] and r['policy_org']==r['sales_org']),
                    bool(r['current_markup'] is not None and r['approval_status']=='APPROVED' and r['valid_from']<=r['billing_date']<r['valid_to']),
                    resolution.get('status')=='RESOLVED' and str(rule.get('rule_id'))==str(version)]
            policy='Policy matched' if all(checks) else 'Missing applicable policy' if not checks[2] else 'Needs validation'
            new=current and (not earlier or price(earlier)!=price(r) or earlier['markup_version_id']!=version)
            key=hashlib.sha256(json.dumps([r,checks,rule],sort_keys=True,default=str).encode()).hexdigest()
            out.append(dict(**r,key=key,checks=checks,policy=policy,level=resolution.get('precedence_level'),
                resolution=resolution.get('status'),rule=rule.get('rule_id'),current=current,new=new,
                label='New billing route' if not earlier else 'Markup change' if changed else 'Price change' if new else 'Current billing',
                before=split(prior),after=split(r),original=split(old),display_currency=currency if r['currency']=='USD' else r['currency'],
                historical=historical,active=active,stock=stock[version],orders=sorted(orders[version]),sold=sorted(sold[version]),reviewed=key in reviewed))
    return sorted(out,key=lambda r:(not r['new'],r['reviewed'],r['ipc'],r['seller_entity']))

@router.get("/pricing/records")
def pricing(period:str=Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),country:str=Query('ALL',pattern='^[A-Z]{2,3}$'),
            currency:str='USD',actor:ActorContext=Depends(get_actor_context)):
    authorize(actor,period)
    with closing(get_db_connection()) as db:
        return rows_for(db,period,country,currency,actor)

@router.post("/pricing/review/{key}")
def review(key:str,period:str=Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),country:str=Query('ALL',pattern='^[A-Z]{2,3}$'),
           actor:ActorContext=Depends(get_actor_context)):
    authorize(actor,period)
    if actor.role_id!='ROLE-PREP': raise HTTPException(403,'Analyst required')
    with closing(get_db_connection()) as db:
        row=next((r for r in rows_for(db,period,country,'USD',actor) if r['key']==key and r['current']),None)
        if not row: raise HTTPException(409,'Billing evidence changed. Refresh before reviewing.')
        if not all(row['checks']): raise HTTPException(409,'Review policy exceptions first.')
        if not row['reviewed']:
            db.execute("INSERT INTO desk_events(period,actor,kind,subject,note,payload) VALUES(?,?,'TP_REVIEW',?,?,?)",
               (period,actor.user_id,key,row['billing_id'],json.dumps(row)))
            db.commit()
        return {'reviewed':True}

