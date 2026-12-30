"""Finance journey read models. The two seeded personas have global demo scope."""
import hashlib
import json
import uuid
from contextlib import closing

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from app.core.read_cache import cached_read
from app.db.state2_db import get_db_connection
from app.auth.rbac import ActorContext

router = APIRouter(prefix="/api/v1/desk")

def _compute_source_version(db, period):
    digest = hashlib.sha256()
    tables = [row[0] for row in db.execute("""SELECT name FROM sqlite_master WHERE type='table'
        AND (name GLOB 'D[0-9][0-9]_*' OR name IN ('canonical_tp_rules','cogs_country_phase_policies'))
        ORDER BY name""")]
    for table in tables:
        cols = [x[1] for x in db.execute(f'PRAGMA table_info("{table}")')]
        where, args = (' WHERE period<=?', (period,)) if "period" in cols else ("", ())
        digest.update(table.encode())
        for row in db.execute(f'SELECT * FROM "{table}"'+where+' ORDER BY rowid', args):
            digest.update(repr(tuple(row)).encode())
    return digest.hexdigest()

def source_version(db, period):
    return cached_read("desk_source_version", (period,), lambda: _compute_source_version(db, period))

def blocks(db, period):
    return db.execute("""SELECT count(*) FROM audit_exceptions WHERE period=? AND severity='CRITICAL'
        AND status NOT IN ('RESOLVED','CLOSED')""",(period,)).fetchone()[0]

def guard(db, row):
    manifest = json.loads(row["manifest_json"])
    if blocks(db,row["period"]):
        raise HTTPException(409,"Resolve critical issues before submitting or approving.")
    if not all(manifest.get(k) for k in ("net_to_zero_verified","gl_reconciled")) or manifest.get("mfr13_gate")!="FINAL_READY":
        raise HTTPException(409,"Reporting controls did not pass.")
    if manifest.get('source_version') != source_version(db,row["period"]):
        raise HTTPException(409,"Sources changed or this run predates version tracking. Recalculate.")

def authorize(actor, period):
    if actor.role_id not in ('ROLE-PREP','ROLE-REVIEW') or not actor.has_permission('financial.normalization.read') or not all(
        '*' in scope for scope in (actor.allowed_entities,actor.allowed_countries,actor.allowed_plants)):
        raise HTTPException(403,"Global demonstration finance scope required.")
    if (actor.period_from and period<actor.period_from) or (actor.period_to and period>actor.period_to):
        raise HTTPException(403,"Outside reporting scope.")

def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS desk_events(
        id INTEGER PRIMARY KEY, period TEXT, actor TEXT, kind TEXT, subject TEXT, note TEXT,
        payload TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP)""")

def records(db, sql, *args):
    return [dict(row) for row in db.execute(sql,args)]

def dashboard(db, period, country, ipc):
    scope = '%' if country=='ALL' else 'DEMO-E-'+country
    plant = '%' if country=='ALL' else 'DEMO-P-'+country+'%'
    result={}
    result['issues']=records(db,"""SELECT exception_id,title,severity,status,owner_role,resolution_note FROM audit_exceptions
        WHERE period=? ORDER BY status, CASE severity WHEN 'CRITICAL' THEN 0 WHEN 'HIGH' THEN 1 ELSE 2 END""",period)
    result['mfr']=db.execute('SELECT count(*) FROM D10_mfr13_snapshot WHERE period=?',(period,)).fetchone()[0]
    result['blocks']=blocks(db,period)
    result['runs']=records(db,"""SELECT run_id,period,run_mode,status,submitted_by,approved_by,manifest_json,created_at
        FROM finance_runs WHERE period=? ORDER BY created_at DESC LIMIT 50""",period)
    version=source_version(db,period) if result['runs'] else None
    for row in result['runs']:
        row['manifest']=json.loads(row.pop('manifest_json') or '{}')
        row['stale']=row['manifest'].get('source_version')!=version
    result['events']=records(db,"SELECT id,actor,kind,subject,note,created FROM desk_events WHERE period=? ORDER BY id DESC", period)
    result['carry']=records(db,"""SELECT a.ipc,a.batch_id,a.plant_id,a.qty,a.uom,a.value_local,a.currency,
        v.previous_markup,v.current_markup,v.valid_from,v.seller_entity,v.buyer_entity,v.markup_version_id
        FROM D08_stock_on_hand a JOIN D22_inventory_movement m ON a.batch_id=m.batch_id AND a.plant_id=m.plant_id
        AND a.ipc=m.ipc AND m.movement_type='RECEIPT' AND m.period<a.period
        JOIN D12_tp_markup_version v ON v.markup_version_id=m.markup_version_id
        WHERE a.period=? AND a.plant_id LIKE ? AND a.qty>0 AND v.current_markup<>v.previous_markup
        ORDER BY a.value_local DESC""",period,plant)
    result['changes']=records(db,"""WITH prices AS (
        SELECT ipc,buyer_entity,seller_entity,period,currency,price_unit,
        SUM(net_value)/NULLIF(SUM(qty),0) AS unit FROM D13_intercompany_bill_line
        WHERE period<=? AND buyer_entity LIKE ? GROUP BY ipc,buyer_entity,seller_entity,period,currency,price_unit),
        compared AS (SELECT *,LAG(unit) OVER(PARTITION BY ipc,buyer_entity,seller_entity,currency,price_unit ORDER BY period) AS before_price,
        MIN(period) OVER(PARTITION BY buyer_entity,seller_entity) AS first_supplier FROM prices)
        SELECT * FROM compared WHERE period=? AND (before_price IS NULL OR ABS(unit-before_price)>0.000001)
        ORDER BY first_supplier DESC,ipc""",period,scope,period)
    result['history']={}
    for key, table, fields in [('variance','mv_investigations','investigation_id,target_id,target_type,confidence_level'),
        ('inventory','inv_normalization_runs','run_id,approved_method,soh_closing_value,git_closing_value,approved_by'),
        ('cogs','cogs_normalization_runs','run_id,active_phase,proposed_adjustment,reported_cogs,approved_by')]:
        result['history'][key]=records(db,f"""SELECT {fields},country,status,created_at,stale_flag FROM {table}
            WHERE period=? AND (?='ALL' OR country=?) ORDER BY created_at DESC""",period,country,country)
    if ipc:
        result['flow']=records(db,"""SELECT DISTINCT order_id,fg_ipc,semi_ipc,production_plant,destination_entity,coverage_fraction
            FROM D14_product_flow_evidence WHERE period=? AND root_rm_ipc=? AND (production_plant LIKE ? OR destination_entity LIKE ?)""",period,ipc,plant,scope)
        result['lots']=records(db,"""SELECT m.batch_id,m.plant_id,m.movement_type,m.order_id,m.signed_qty,m.uom,m.signed_value,
            m.currency,m.posting_date,v.seller_entity,v.current_markup FROM D22_inventory_movement m
            LEFT JOIN D12_tp_markup_version v USING(markup_version_id)
            WHERE m.period=? AND m.ipc=? AND m.plant_id LIKE ? ORDER BY m.posting_date,m.batch_id""",period,ipc,plant)
        result['stock']=records(db,"SELECT batch_id,plant_id,qty,uom,value_local,currency FROM D08_stock_on_hand WHERE period=? AND ipc=? AND plant_id LIKE ?",period,ipc,plant)
        result['git']=records(db,"SELECT shipment_id,qty,uom,value_local,currency,ownership_entity FROM D09_goods_in_transit WHERE period=? AND ipc=? AND to_plant LIKE ?",period,ipc,plant)
        result['downstream']=records(db,"""SELECT DISTINCT a.output_ipc AS intermediate,a.plant_id,b.output_ipc AS finished,
            b.order_id,s.entity_id,s.net_revenue,s.standard_cogs,s.currency,s.billing_id
            FROM D03_process_order_component a JOIN D03_process_order_component b ON b.input_batch_id=a.output_batch_id AND b.component_ipc=a.output_ipc
            LEFT JOIN D20_sales_billing_line s ON s.batch_id=b.output_batch_id AND s.period=? AND s.is_intercompany='false'
            WHERE a.component_ipc=? AND a.plant_id LIKE ? AND substr(b.finish_ts,1,7)=?""",period,ipc,plant,period)
    result['products']=records(db,"""SELECT fg_ipc,entity_id,currency,sum(net_revenue) AS revenue,sum(standard_cogs) AS cost
        FROM D20_sales_billing_line WHERE period=? AND entity_id LIKE ? AND lower(CAST(is_intercompany AS TEXT)) IN ('false','0','no','n')
        GROUP BY fg_ipc,entity_id,currency ORDER BY fg_ipc""",period,scope)
    return result

from app.auth.rbac import get_actor_context

@router.get("")
def desk(period:str=Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),country:str=Query("ALL",pattern="^[A-Z]{2,3}$"),ipc:str="",actor:ActorContext=Depends(get_actor_context)):
    authorize(actor,period)
    with closing(get_db_connection()) as db:
        setup(db)
        db.execute('BEGIN')
        return dashboard(db,period,country,ipc)

class Action(BaseModel):
    period:str=Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    kind:str
    subject:str=Field(min_length=1,max_length=120)
    note:str=Field(default="",max_length=1500)
    payload:dict=Field(default_factory=dict)

@router.post("")
def act(body:Action,actor:ActorContext=Depends(get_actor_context)):
    authorize(actor,body.period)
    with closing(get_db_connection()) as db:
        setup(db)
        db.execute("BEGIN IMMEDIATE")
        kind=body.kind
        payload={}
        if kind in ('SCENARIO','ROUTE'):
            if actor.role_id!='ROLE-PREP':
                raise HTTPException(403,'Analyst required.')
            from app.api.v1_routes import ForecastRunRequest, OptimizerSolveRequest
            from app.domains.planning.forecast_engine import generate_tp_impact_forecast
            from app.domains.planning.optimizer_engine import solve_after_tax_route_optimization
            try:
                cls,fn=(ForecastRunRequest,generate_tp_impact_forecast) if kind=='SCENARIO' else (OptimizerSolveRequest,solve_after_tax_route_optimization)
                inputs=cls(**{**body.payload,'period':body.period}).model_dump()
            except ValueError as error:
                raise HTTPException(422,str(error))
            payload={'inputs':inputs,'source_version':source_version(db,body.period),'result':fn(**inputs)}
            if kind=='SCENARIO':
                payload['baseline']=fn(**{**inputs,'tp_shock_pct':0,'demand_multiplier':1})
        elif kind in ('HANDOVER','ACKNOWLEDGE'):
            row=db.execute("SELECT * FROM finance_runs WHERE run_id=? AND period=? AND is_immutable=1 AND status='APPROVED'",
                (body.subject,body.period)).fetchone()
            if not row:
                raise HTTPException(409,"An approved version is required.")
            expected=row['submitted_by'] if kind=='HANDOVER' else row['approved_by']
            if expected!=actor.user_id:
                raise HTTPException(403,"Only the assigned participant can perform this action.")
            previous=db.execute("SELECT kind FROM desk_events WHERE subject=? AND kind IN ('HANDOVER','ACKNOWLEDGE') ORDER BY id DESC LIMIT 1",(body.subject,)).fetchone()
            if (kind=='HANDOVER' and previous) or (kind=='ACKNOWLEDGE' and (not previous or previous[0]!='HANDOVER')):
                raise HTTPException(409,"Invalid handover state.")
            guard(db,row)
            payload={'manifest':json.loads(row['manifest_json']),'recipient':row['approved_by']}
        elif kind in ('SUBMIT','RETURN','REJECT'):
            row=db.execute("SELECT * FROM finance_runs WHERE run_id=? AND period=?",(body.subject,body.period)).fetchone()
            if not row:
                raise HTTPException(404,"Unknown calculation")
            if kind=='SUBMIT':
                if actor.user_id!=row['submitted_by'] or not actor.has_permission('financial.normalization.submit'):
                    raise HTTPException(403,"Only the preparer can submit.")
                if row['status']!='COMPLETED' or row['run_mode']!='FINAL':
                    raise HTTPException(409,"Recalculate a new final version before submission.")
                guard(db,row)
                status='SUBMITTED'
            else:
                if not actor.has_permission('financial.normalization.approve') or actor.user_id==row['submitted_by']:
                    raise HTTPException(403,"Independent controller required.")
                if row['status']!='SUBMITTED' or not body.note.strip():
                    raise HTTPException(409,"Select a pending submission and explain the decision.")
                status='RETURNED' if kind=='RETURN' else 'REJECTED'
            db.execute('UPDATE finance_runs SET status=? WHERE run_id=?',(status,body.subject))
            payload=json.loads(row['manifest_json'])
        else:
            raise HTTPException(422,'Unsupported action')
        event=db.execute("INSERT INTO desk_events(period,actor,kind,subject,note,payload) VALUES(?,?,?,?,?,?)",
            (body.period,actor.user_id,kind,body.subject,body.note,json.dumps(payload,default=str)))
        db.commit()
        return {'id':event.lastrowid}

@router.get("/{event_id}")
def snapshot(event_id:int,actor:ActorContext=Depends(get_actor_context)):
    with closing(get_db_connection()) as db:
        setup(db)
        row=db.execute('SELECT period,payload FROM desk_events WHERE id=?',(event_id,)).fetchone()
        if not row:
            raise HTTPException(404,"Unknown snapshot")
        authorize(actor,row['period'])
        return json.loads(row['payload'])


def check_mfr():
    """Watch imported snapshots for the demo analyst's existing draft scopes."""
    from app.auth.rbac import _load_actor_from_db
    from app.domains.inventory.inventory_workspace_service import run_inventory_normalization
    from app.domains.finance.scope import financial_scope
    with closing(get_db_connection()) as db:
        setup(db)
        db.execute("""CREATE TABLE IF NOT EXISTS desk_mfr(
            period TEXT, country TEXT, currency TEXT, version TEXT, PRIMARY KEY(period,country,currency))""")
        scopes=records(db,"""SELECT DISTINCT period,country,currency FROM inv_normalization_runs
            WHERE created_by='analyst.finance' AND status IN ('CALCULATED','DRAFT') AND stale_flag=0""")
        for row in scopes:
            period,country,currency=row['period'],row['country'],row['currency']
            key=(period,country,currency)
            entries=records(db,'SELECT * FROM D10_mfr13_snapshot WHERE period=? ORDER BY report_id,line_id',period)
            version=hashlib.sha256(repr(entries).encode()).hexdigest()
            previous=db.execute("SELECT version FROM desk_mfr WHERE period=? AND country=? AND currency=?",key).fetchone()
            if previous and previous[0]==version:
                continue
            if not previous:
                db.execute('INSERT OR IGNORE INTO desk_mfr VALUES(?,?,?,?)',(*key,version))
                db.commit()
                continue
            valid=entries and all(x['checksum'] and x['report_version'] and x['amount'] is not None for x in entries)
            if not valid:
                continue
            actor=_load_actor_from_db(user_id='analyst.finance',requested_role_name=None,
                acting_mode='BACKGROUND',correlation_id='mfr-'+uuid.uuid4().hex)
            authorize(actor,period)
            result=run_inventory_normalization(actor=actor,period=period,country=country,currency=currency,
                scope=financial_scope(actor,country if country!='ALL' else None))
            db.execute("""UPDATE inv_normalization_runs SET stale_flag=1 WHERE period=? AND country=? AND currency=?
                AND created_by='analyst.finance' AND status IN ('CALCULATED','DRAFT') AND run_id!=?""",(*key,result['run_id']))
            db.execute("UPDATE desk_mfr SET version=? WHERE period=? AND country=? AND currency=?",(version,*key))
            db.execute("""INSERT INTO desk_events(period,actor,kind,subject,note,payload)
                VALUES(?,'system','MFR_REFRESH',?,?,?)""",(period,result['run_id'],country+' inventory refreshed. Validate the new calculation.',json.dumps({'version':version})))
            db.commit()
