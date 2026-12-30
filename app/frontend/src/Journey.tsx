import {AnalystHome} from './AnalystHome'
import React,{useEffect,useState} from 'react'
import {v1Api,ActorProfile} from './services/v1Api'
import {ArrowRight,CheckCircle2,Clock3,AlertTriangle} from 'lucide-react'
import './desk.css'
export const labels:Record<string,string>={
  "overview": "Analyst Workspace",
  "policies": "Transfer Pricing",
  "impact": "Product Flow Explorer",
  "variance": "Manufacturing Variance",
  "cogs": "Standard COGS",
  "inventory": "Inventory & GIT",
  "country": "Country Profitability",
  "reconciliation": "Financial Reconciliation",
  "exceptions": "Exceptions",
  "reports": "Reports & Submissions",
  "forecast": "Forecast & Scenarios",
  "optimization": "Flow Optimization"
}
export const tabsFor:Record<string,string[]>={
  "overview": [],
  "policies": [
    "Current Month",
    "Previous Months",
    "TP Master Data",
    "Change Requests"
  ],
  "impact": [
    "Flow Trace",
    "BOM Explorer",
    "Financial Exposure"
  ],
  "variance": [
    "Variance Overview",
    "Investigations",
    "Adjustment History"
  ],
  "cogs": [
    "Normalization",
    "Phase Transition",
    "History"
  ],
  "inventory": [
    "Stock on Hand",
    "Goods in Transit",
    "Cost Layers & Consumption",
    "Normalization History"
  ],
  "country": [
    "Profitability Overview",
    "Impact Allocation",
    "Product Analysis"
  ],
  "reconciliation": [
    "Reconciliation Summary",
    "Differences",
    "Finance Excel Comparison",
    "Consolidation Checks"
  ],
  "exceptions": [
    "Open Issues",
    "Awaiting Response",
    "Resolved"
  ],
  "reports": [
    "My Reporting Checklist",
    "Reports",
    "Review & Submissions"
  ],
  "forecast": [
    "Exposure Forecast",
    "Scenario Simulator",
    "Saved Scenarios"
  ],
  "optimization": [
    "Current Flow",
    "Optimize",
    "Compare Alternatives",
    "Recommendations"
  ]
}
type Row=Record<string,any>
type Props={runId?:string;actor:ActorProfile;period:string;country:string;currency:string;page:string;tab:number;item:any;pick:(r:any)=>void;go:(page:string,tab?:number)=>void;native:(index:number,page?:string)=>React.ReactNode;selectRun:(id:string)=>void}
const n=(x:any)=>x==null?'Unavailable':Number(x).toLocaleString('en-US',{maximumFractionDigits:4})
const pct=(x:number)=>n(x*100)+'%'
const nice=(s:string)=>s.replace(/_/g,' ')
function Facts({data}:{data:Row}){
 return <dl className="facts">{Object.entries(data).filter(([,v])=>v!=null&&typeof v!=='object').map(([k,v])=><div key={k}><dt>{nice(k)}</dt><dd>{String(v)}</dd></div>)}</dl>
}
function List({rows,draw,empty='No matching records for this scope.'}:{rows:Row[];draw:(r:Row)=>React.ReactNode;empty?:string}){
 const [limit,set]=useState(6)
 return <>{!rows.length&&<p className="quiet">{empty}</p>}{rows.slice(0,limit).map((r,i)=><div className="entry" key={i}>{draw(r)}</div>)}{rows.length>limit&&<button className="link" onClick={()=>set(limit+12)}>Show more · {rows.length-limit} remaining</button>}</>
}
export function Desk({runId,actor,period,country,currency,page,tab,item,pick,go,native,selectRun}:Props){
 const reviewer=actor.active_role_id==='ROLE-REVIEW'
 const [response,set]=useState<Row>(),[extra,setExtra]=useState<any>(),[reserve,setReserve]=useState<any>(),[error,fail]=useState(''),[busy,wait]=useState(false),[revision,refresh]=useState(0)
 const [note,write]=useState(''),[query,search]=useState(''),[snapshot,show]=useState<Row>(),[notice,tell]=useState('')
 const ipc=item?.ipc||''
 const key=page+tab
 const needsExtra=['reports1','reconciliation2','reconciliation3','country1','policies3','exceptions1','optimization3'].includes(key)
 useEffect(()=>{
  if(!['overview','reports','inventory'].includes(page))return
  const timer=window.setInterval(()=>{if(!document.hidden)refresh(v=>v+1)},60000)
  return ()=>window.clearInterval(timer)
 },[page])
 useEffect(()=>{
  let live=true
  const loadBase=async()=>{
   const [d,receipts]=await Promise.all([
    v1Api.desk(period,country,ipc),
    v1Api.receipts(period,country).catch(()=>[]),
   ])
   if(live)set({...d,receipts,checked:new Date().toLocaleString('en-GB',{timeZone:'UTC',day:'numeric',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit'})})
  }
  loadBase().catch(e=>{if(live)fail(e.message)})
  return ()=>{live=false}
 },[revision,period,country,ipc])
 useEffect(()=>{
  let live=true
  setExtra(undefined)
  const loadExtra=async()=>{
   const [ex,inventory]=await Promise.all([
    key==='reports1'?v1Api.reportsCatalog(period,runId):key==='reconciliation2'?v1Api.parallelReconciliation({period,...(country==='ALL'?{}:{country})}):
    key==='reconciliation3'||key==='country1'?v1Api.countryBridge(period,undefined,'ALL',undefined,currency):
    key==='policies3'||key==='exceptions1'||key==='optimization3'?v1Api.workflowItems(period):
    page==='overview'?v1Api.workspaceIntelligence({period,country,currency}):null,
    page==='overview'&&!reviewer?v1Api.invWorkspaceOverview({period,country,currency}).catch(()=>null):null
   ])
   if(live){setExtra(ex);setReserve(inventory?.summary?.cost_layer_tp_adjustment)}
  }
  loadExtra().catch(e=>{if(live)fail(e.message)})
  return ()=>{live=false}
 },[revision,period,country,key,currency,runId])
 async function run(fn:()=>Promise<any>,msg:string){
  if(busy)return
  wait(true);fail('');tell('')
  try{await fn();tell(msg);refresh(i=>i+1);write('')}catch(e:any){fail(e.message)}finally{wait(false)}
 }
 const chooseMaterial=<form onSubmit={e=>{e.preventDefault();if(query.trim())pick({ipc:query.trim().toUpperCase()})}} className="line">
   <input className="rounded border p-2" value={query} onChange={e=>search(e.target.value)} required aria-label="Material ID" placeholder="Material ID"/>
   <button className="act">Load material</button></form>
 const jump=(title:string,id:string,t=0)=>actor.navigation.some(a=>a.page_id===id)?<button className="link" onClick={()=>go(id,t)}>{title}<ArrowRight size={15}/></button>:null
 const box=(title:string,node:React.ReactNode)=><section className="sheet"><h2>{title}</h2>{node}</section>
 const input=<textarea aria-label="Supporting evidence or decision reason" value={note} onChange={e=>write(e.target.value)} placeholder="Describe the issue or decision and cite the supporting document or calculation."/>
 const press=(title:string,fn:()=>void,disabled=false)=><button className="act" disabled={disabled||busy} onClick={fn}>{title}</button>
 const filter=<input type="search" aria-label="Filter results" placeholder="Find a material, batch or entity" value={query} onChange={e=>search(e.target.value)}/>
 const matches=(r:Row)=>Object.values(r).join(' ').toLowerCase().includes(query.trim().toLowerCase())
 const feedback=<>{error&&<div role="alert" className="warn">{error} {press('Retry',()=>{fail('');refresh(i=>i+1)})}</div>}{notice&&<p role="status" className="ok">{notice}</p>}{busy&&<p role="status">Processing…</p>}</>
 const data=response
 if(!data||!data.issues||(needsExtra&&!extra))return <div className="desk">{feedback}{!error&&<p role="status">Checking financial records…</p>}</div>
 const {issues,runs,events,receipts,blocks,mfr,history}=data
 const open=issues.filter((r:Row)=>r.status==='OPEN')
 const pending=runs.filter((r:Row)=>r.status==='SUBMITTED')
 const prior=receipts.filter((r:Row)=>r.valid_from.slice(0,7)<period)
 const fresh=receipts.filter((r:Row)=>r.valid_from.slice(0,7)===period)
 const latest=runs[0]
 const historyList=(rows:Row[])=><List rows={rows} draw={r=><details><summary>{r.target_id||r.run_id||r.subject} · {nice(r.status||r.kind)} {r.stale_flag?' · Recalculate':''} · {r.created_at||r.created}</summary><Facts data={r}/></details>}/>
 const checks=<>{[
  [mfr>0,'MFR13 inventory source',mfr+' rows','inventory',1],
  [!blocks,'Critical exceptions',blocks+' open','exceptions',0],
  [latest?.manifest.gl_reconciled,'General ledger',latest?.manifest.gl_reconciled?'Reconciled':'Review required','reconciliation',0],
  [latest?.manifest.net_to_zero_verified,'Group balance',latest?.manifest.net_to_zero_verified?'Balanced':'Check consolidation','reconciliation',3],
  [latest&&!latest.stale,'Calculation version',latest?.stale?'Sources need revalidation':latest?.run_id||'Not calculated','reports',2]
 ].map(([pass,title,status,id,t])=><div className="entry line" key={title}>{pass?<CheckCircle2 color="#137663" size={18}/>:<AlertTriangle color="#a3570a" size={18}/>}<b>{title}</b>{jump(String(status),id,t)}</div>)}</>
 const receiptList=(rows:Row[])=><>{filter}<List rows={rows.filter(matches)} draw={r=><div className="line"><div><b>{r.material||r.ipc}</b><p>{r.batch_id} · {r.signed_qty} {r.uom} · {r.posting_date}</p><p>{r.seller_entity} → {r.plant_id}</p></div><div><b>{pct(r.previous_markup)} → {pct(r.current_markup)}</b><p>Markup from {r.valid_from}</p></div>{press('Trace receipt',()=>{pick(r);go('impact')})}</div>}/></>
 const impact=extra?.finance
 const status=(row:Row)=>row?.stale_flag?'Recalculate':row?.status||'Review applicability'
 function home(){
  if(reviewer)return <>{box('Awaiting controller review',<><p>{pending.length} submitted packages across all entities</p>{jump('Review submissions','reports',2)}</>)}{box('Reporting controls',checks)}{native(0)}</>
  return <AnalystHome data={{...data!,extra,reserve}} period={period} country={country} currency={currency} go={go} pick={pick} evidence={()=>native(0)}/>
 }
 function packages(){
  const decide=(kind:string,r:Row)=>run(()=>v1Api.deskAct({kind,period,subject:r.run_id,note}),kind==='SUBMIT'?'Submitted for independent review.':kind==='HANDOVER'||kind==='ACKNOWLEDGE'?'Internal handover updated.':'Decision recorded. Recalculate to prepare a new version.')
  return <>
   {box('Group reporting package',<><p>All entities · {period}. Approval locks this version. SAP posting is separate.</p>
   {!reviewer&&<div className="line">{['PRELIMINARY','FINAL'].map(mode=><React.Fragment key={mode}>{press(mode==='FINAL'?'Calculate final version':'Calculate preview',()=>run(async()=>{
    const out=await v1Api.executeCloseRun({period,run_mode:mode,sync:true,decomposition_mode:'cost_first',variance_basis:'actual_qty',inventory_method:'FIFO'})
    if(out.job?.status!=='COMPLETED')throw Error(out.job?.error_text||'Calculation not complete')
    selectRun(out.run_id)
   },'Calculated. Review the controls and figures before submission.'),mode==='FINAL'&&(!mfr||blocks>0))}</React.Fragment>)}</div>}
   {blocks>0&&<p className="warn">Resolve {blocks} critical issues before final submission. {jump('Open issues','exceptions')}</p>}
   {input}<List rows={runs} draw={r=><><div className="line"><div><b>{r.run_id} · {r.run_mode}</b><p>{r.submitted_by} · {r.created_at}</p></div><b>{r.status}{r.stale&&r.status!=='APPROVED'?' · Recalculate':''}</b></div>
    <Facts data={r.manifest}/>
    {events.filter((e:Row)=>e.subject===r.run_id).map((e:Row)=><p key={e.id}>{e.kind} · {e.actor} · {e.note}</p>)}
    <div className="line">{!reviewer&&r.status==='COMPLETED'&&r.run_mode==='FINAL'&&r.submitted_by===actor.user_id&&press('Submit version',()=>decide('SUBMIT',r),!!blocks||r.stale||r.manifest.mfr13_gate!=='FINAL_READY')}
    {reviewer&&r.status==='SUBMITTED'&&<>{press('Request changes',()=>decide('RETURN',r),!note.trim())}{press('Reject',()=>decide('REJECT',r),!note.trim())}{press('Approve & lock',()=>{if(confirm('Permanently lock '+r.run_id+'?'))run(()=>v1Api.approveCloseRun(r.run_id),'Approved and locked.')},!!blocks||r.stale)}</>}
    {r.status==='APPROVED'&&!r.stale&&r.submitted_by===actor.user_id&&!events.some((e:Row)=>e.kind==='HANDOVER'&&e.subject===r.run_id)&&press('Hand over to '+r.approved_by,()=>decide('HANDOVER',r))}
    {r.approved_by===actor.user_id&&events.some((e:Row)=>e.kind==='HANDOVER'&&e.subject===r.run_id)&&!events.some((e:Row)=>e.kind==='ACKNOWLEDGE'&&e.subject===r.run_id)&&press('Confirm receipt',()=>decide('ACKNOWLEDGE',r))}
    <button className="link" onClick={()=>{selectRun(r.run_id);go('reports',1)}}>View reports →</button></div></>}/>
   </>)}
  </>
 }
 function workflow(route=false){
  const target=route?'Supply Chain Manager':'Transfer Pricing / Tax Specialist'
  const kind=route?'ROUTE_REVIEW':'PRICING_CORRECTION'
  return box(route?'Request stakeholder review':'Request a policy correction',<>
   <p>{target} · {ipc||'Select a material below'} · Only an authorized owner can change a policy.</p>
   {!route&&<input placeholder="Material ID" aria-label="Material ID" value={query} onChange={e=>search(e.target.value)}/>}
   {input}
   {press('Send for review',()=>run(()=>v1Api.workflowHandoff({workflow_type:kind,title:route?'Evaluate proposed route':'Review pricing for '+(query||ipc),target_role:target,period,country,material_id:query||ipc||undefined,summary:note}),'Review request sent.'),!note.trim()||(!route&&!(query.trim()||ipc)))}
   <List rows={extra.items.filter((r:Row)=>r.workflow_type===kind)} draw={r=><details><summary>{r.title} · {r.status}</summary><Facts data={r}/></details>}/>
  </>)
 }
 function saved(kind:string){
  return box(kind==='ROUTE'?'Saved route comparisons':'Saved simulations',<>
   <List rows={events.filter((e:Row)=>e.kind===kind)} draw={r=><div className="line"><div><b>{r.subject}</b><p>{r.created} · {r.actor} · Simulation only</p></div>{press('Open version',()=>run(async()=>show(await v1Api.snapshot(r.id)),''))}</div>}/>
   {snapshot&&<><Facts data={snapshot.inputs}/><Facts data={snapshot.result}/>
    {snapshot.baseline&&<div className="tiles">{[snapshot.baseline,snapshot.result].map((x,i)=><div key={i}><b>{i?'Scenario':'Baseline'}</b>{x.forecast_horizon.map((r:Row,j:number)=><Facts data={r} key={j}/>)}</div>)}</div>}
    {snapshot.result.feasible_routes&&<List rows={[...snapshot.result.feasible_routes,...snapshot.result.excluded_infeasible_routes]} draw={r=><Facts data={r}/>}/>}
    <details><summary>Version and source evidence</summary><Facts data={snapshot}/></details></>}
  </>)
 }
 function content():React.ReactNode{
  if(!data)return null
  switch(key){
   case 'overview0':return home()
   case 'policies0':return <>
    {box('Intercompany billing changes',<><p>Average billed value per unit against the preceding period with billing, by supplier and currency. Mix can affect this comparison.</p>
    <List rows={data.changes} empty="No new billing differences found. Earlier revisions may still affect costs." draw={r=><div className="line"><div><b>{r.ipc} · {r.seller_entity} → {r.buyer_entity}</b><p>{r.first_supplier===period?'New supplier':r.before_price==null?'First billing':n(r.before_price)} → {n(r.unit)} {r.currency}</p></div><button className="link" onClick={()=>{pick({ipc:r.ipc});go('impact')}}>Trace material →</button></div>}/>
    {jump(prior.length+' receipts with earlier increases','policies',1)}</>)}
    {box('Receipts under newly increased markups',receiptList(fresh))}
   </>
   case 'policies1':return <>{box('Earlier receipts still in stock',<List rows={data.carry} draw={r=><div className="line"><div><b>{r.ipc} · {r.batch_id}</b><p>{n(r.qty)} {r.uom} remaining · {n(r.value_local)} {r.currency} carrying value</p><p>{pct(r.previous_markup)} → {pct(r.current_markup)}</p></div>{press('Inspect layers',()=>{pick(r);go('inventory',2)})}</div>}/>)}{box('Earlier increases on current receipts',<><p>These receipts show earlier pricing policies. Check stock and consumption before attributing exposure.</p>{receiptList(prior)}</>)}</>
   case 'policies2':return <>{item&&box('Selected pricing evidence',<Facts data={item}/>)}{jump('Request a correction','policies',3)}{native(0)}<details><summary>Precedence and supplier isolation</summary>{native(1)}</details></>
   case 'policies3':return workflow()
   case 'impact0':return <>{native(0)}<details><summary>Trace batch genealogy</summary>{native(2)}</details></>
   case 'impact1':return native(1)
   case 'impact2':return <>{chooseMaterial}
    {!ipc?box('Select the source material',<>{jump('Choose a receipt','policies',1)}</>):<>
     {box('Recorded material movements',<><p>Physical movements by batch. Accounting valuation uses the inventory policy.</p>
      <List rows={data.lots} draw={r=><details><summary>{nice(r.movement_type)} · {n(r.signed_qty)} {r.uom} · {r.batch_id} · {r.order_id||r.seller_entity}</summary><Facts data={r}/></details>}/>
      {data.lots.some((r:Row)=>r.order_id)&&jump('Investigate production orders','variance',1)}</>)}
     {box('Stock and shipments',<><List rows={[...data.stock,...data.git]} draw={r=><Facts data={r}/>}/>{jump('Review valuation','inventory',data.stock.length?0:1)}</>)}
     {box('Downstream products and sales',<><p>Linked production and billing evidence. Sales amounts cover whole billing lines.</p><List rows={[...data.downstream,...data.flow]} draw={r=><Facts data={r}/>}/>{jump('Review sold costs','cogs')}</>)}
    </>}
   </>
   case 'variance1':return native(1)
   case 'variance2':return native(2)
   case 'cogs1':return native(1)
   case 'cogs2':return native(2)
   case 'inventory0':case 'inventory1':case 'inventory2':case 'inventory3':return native(tab)
   case 'country1':case 'reconciliation3':return box('Group allocation and consolidation',<>
    <p>{extra.group_totals.net_to_zero_verified?'Internal adjustments balance across the group.':'Group balance requires investigation.'} External duties are shown separately.</p>
    <List rows={extra.country_rows} draw={r=><div className="line"><div><b>{r.entity_id}</b><p>External duties {n(r.external_duties_non_eliminable)}</p></div><span>{n(r.reported_profit)} → {n(r.normalized_profit)} {r.currency}</span><b>TP {n(r.tp_adjustment)}</b></div>}/>
    <Facts data={extra.group_totals}/>{jump('Investigate differences','reconciliation',1)}
   </>)
   case 'country2':return box('External sales by finished product',<>{filter}<List rows={data.products.filter(matches)} draw={r=><div className="line"><b>{r.fg_ipc} · {r.entity_id}</b><p>Revenue {n(r.revenue)} · Standard cost {n(r.cost)} {r.currency}</p><button className="link" onClick={()=>{pick({ipc:r.fg_ipc});go('impact',1)}}>Inspect BOM →</button></div>}/>{country!=='ALL'&&<p>Sales are grouped by billing entity. A manufacturing country may have no external billing.</p>}</>)
   case 'reconciliation2':return box('Parallel Finance workbook comparison',<>
    <p>{extra.matched_within_tolerance} of {extra.total_rows} within tolerance · {extra.out_of_tolerance_count} differences. Uses imported Finance reference cells.</p>
    <List rows={[...extra.comparisons].sort((a,b)=>Number(b.absolute_diff)-Number(a.absolute_diff))} draw={r=><details><summary>{r.entity_id} · {r.component} · {n(r.expected_amount)} → {n(r.calculated_amount)} · {nice(r.status)}</summary><Facts data={r}/></details>}/>{jump('Manage issues','exceptions')}
   </>)
   case 'exceptions1':return box('Assigned requests and responses',<List rows={extra.items.filter((r:Row)=>!['CLOSED','RESOLVED','APPROVED','REJECTED'].includes(r.status))} draw={r=><details><summary>{r.title} · {r.current_owner_role}</summary><Facts data={r}/></details>}/>)
   case 'exceptions2':return native(12)
   case 'reports0':return box('Group reporting controls',<>{checks}{jump('Calculate and review a package','reports',2)}</>)
   case 'reports1':return <>{box('Report previews',<>
     <p>{runId||'Unsubmitted draft'} · Current source data · All authorized entities · USD</p>
     {Object.values<Row>(extra.reports).map(r=><details className="entry" key={r.title}><summary>{r.title}</summary>
       {r.summary&&<Facts data={r.summary}/>}<List rows={r.rows||[]} draw={x=><Facts data={x}/>}/></details>)}
    </>)}{native(0)}<details><summary>Audit and export evidence</summary>{native(1)}</details></>
   case 'reports2':return packages()
   case 'forecast2':return saved('SCENARIO')
   case 'optimization2':return <>{native(2)}{saved('ROUTE')}</>
   case 'optimization3':return <>{saved('ROUTE')}{workflow(true)}</>
   default:return native(tab)
  }
 }
 return <div className="desk">{feedback}
  {ipc&&page!=='overview'&&<div className="context"><b>{item.material||ipc}</b> {item.batch_id} {item.seller_entity} {item.current_markup!=null&&' · '+pct(item.previous_markup)+' → '+pct(item.current_markup)}<button className="link" onClick={()=>pick(undefined)}>Clear reference ×</button><p>Investigation reference · Financial totals use each panel’s reporting scope.</p></div>}
  {content()}
  {page==='impact'&&tab<2&&jump('Review financial exposure','impact',2)}
  {page==='variance'&&tab===0&&jump('Investigate a process order','variance',1)}
  {page==='cogs'&&tab===0&&jump('Evaluate phase transition','cogs',1)}
  {page==='reconciliation'&&jump('Check reporting readiness','reports')}
  {page==='forecast'&&tab===0&&jump('Simulate a scenario','forecast',1)}
  {page==='optimization'&&tab===0&&jump('Optimize this flow','optimization',1)}
 </div>
}

