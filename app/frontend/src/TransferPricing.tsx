import React,{useEffect,useState} from 'react'
import {ArrowRight,ChevronRight,Search,Info,CheckCircle2,AlertCircle,CalendarDays,Tag,Box,Factory,Package,FileText,User,Paperclip,Filter,Check,X,FlaskConical} from 'lucide-react'
import {v1Api} from './services/v1Api'
import {geography} from './AnalystHome'
import './pricing.css'

type Row=Record<string,any>
type Props={initial?:{records:Row[];requests:Row[]};period:string;country:string;currency:string;tab:number;item?:Row;pick:(x:any)=>void;go:(id:string,tab?:number)=>void;review:boolean}
const fmt=(value:string,day=false)=>value?new Date(value.slice(0,7)+(day&&value.length>=10?value.slice(7,10):'-01')+'T00:00:00Z').toLocaleDateString('en-GB',{month:day?'short':'long',year:'numeric',day:day?'2-digit':undefined,timeZone:'UTC'}):'Unknown'
const place=(id:string)=>geography[id?.replace('DEMO-E-','')]||id
const lane=(r:Row)=>place(r.seller_entity)+' → '+place(r.buyer_entity)
const name=(r:Row)=>r.material||r.ipc
const money=(v:any,r:Row)=>v==null?'Unavailable':Number(v).toLocaleString('en-US',{style:'currency',currency:r.display_currency,minimumFractionDigits:0,maximumFractionDigits:3})
const unit=(v:any,r:Row)=>v==null?'Unavailable':money(v,r)+'/'+r.uom.toLowerCase()
const matched=(r:Row)=>r.checks.every(Boolean)
const complete=(r:Row)=>['APPROVED','REJECTED','COMPLETED','CLOSED','RESOLVED','EXECUTIVE_APPROVED','EXECUTIVE_REJECTED'].includes(r.status)
const state=(r:Row)=>r.status==='IN_REVIEW'?'Awaiting approval':['RETURNED_FOR_REVISION','CLARIFICATION_REQUESTED'].includes(r.status)?'Changes requested':r.status.toLowerCase().replace(/_/g,' ')
const arrow=<ArrowRight size={17}/>
function Comparison({row:r}:{row:Row}){
 const a=r.before,b=r.after
 if(!b)return <p>Price unit missing. Check the billing record.</p>
 const delta=a?Number(b.total)-Number(a.total):null
 const scale=Math.max(Number(a?.total||0),Number(b.total),1)
 return <>
  <div className="tp-prices"><div>Previous price<strong>{unit(a?.total,r)}</strong></div>{arrow}
  <div>Revised price<strong>{unit(b.total,r)}{delta!==null&&<em>{delta>0?'+':''}{unit(delta,r)}</em>}</strong></div></div>
  <h3>Price composition</h3>
  {[a,b].map((x,i)=>x&&<div className="tp-bar" key={i}><span>{i?'Revised':'Previous'} price<small>{fmt(x.date,true)}</small></span>
   {x.base==null||Number(x.premium)<0?<span>Base cost or markup breakdown unavailable</span>:<div>
    <div style={{width:100*Number(x.total)/scale+'%'}}><span style={{flexGrow:Number(x.base)}}>Base cost {money(x.base,r)}</span>
    <span style={{flexGrow:Number(x.premium)}}>Markup {money(x.premium,r)}</span></div></div>}</div>)}
  <div className="tp-note"><Info/>{!a?'No preceding comparable invoice is available.':!delta?'The two recorded unit prices are equal.':a.base!=null&&a.base===b.base?'The '+(delta>0?'increase':'decrease')+' comes entirely from markup at the same base cost.':'Compare the base cost and markup against the previous invoice.'}</div>
 </>
}
function Source({row:r}:{row:Row}){
 return <dl className="tp-facts">{Object.entries({'Invoice':r.billing_id,'Previous invoice':r.before?.invoice,'Purchase order':r.po_id,'Receipt batch':r.batch_id,'Receiving plant':r.buyer_plant,'Billed unit price':r.unit_price+' '+r.currency+' per '+r.price_unit+' '+r.uom,'Policy ID':r.policy_id,'Revision':r.markup_version_id,'Effective from':r.valid_from,'Valid until (exclusive)':r.valid_to,'Sales organization':r.sales_org,'Pricing group':r.pricing_group,'Selected rule':r.rule,'Approval':r.approval_status,'Stock batches':r.stock.map((x:Row)=>x.batch_id).join(', '),'Production orders':r.orders.join(', '),'Sales invoices':r.sold.join(', ')}).map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v||'—'}</dd></div>)}</dl>
}
export function TransferPricing({initial,period,country,currency,tab,item,pick,go,review}:Props){
 const [rows,setRows]=useState<Row[]|undefined>(initial?.records),[requests,setRequests]=useState<Row[]>(initial?.requests||[])
 const [query,search]=useState(''),[filter,change]=useState(''),[done,finish]=useState(false)
 const [selected,select]=useState(''),[error,fail]=useState(''),[busy,wait]=useState(false)
 const [panel,open]=useState(''),[text,write]=useState(''),[message,tell]=useState('')
 const [tick,reload]=useState(0)
 useEffect(()=>{
  let live=true
  Promise.all([v1Api.pricing(period,country,currency),v1Api.workflowItems(period)]).then(([list,inbox])=>{
   if(!live)return
   setRows(list);setRequests(inbox.items.filter(x=>x.workflow_type==='PRICING_CORRECTION'&&(country==='ALL'||x.country===country||x.country==='ALL')).reverse())
  }).catch(e=>{if(live)fail(e.message)})
  return ()=>{live=false}
 },[period,country,currency,tick])
 useEffect(()=>{search('');change('');select('');finish(false);open('');write('');tell('')},[tab])
 async function save(operation:()=>Promise<void>){
  wait(true);fail('')
  try{await operation();open('');write('');reload(x=>x+1)}catch(e:any){fail(e.message)}finally{wait(false)}
 }
 const errorBox=error&&<div role="alert" className="tp-note caution">{error}<button onClick={()=>{fail('');reload(x=>x+1)}}>Retry</button></div>
 if(!rows)return <div className="tp">{errorBox||'Loading transfer pricing records…'}</div>
 const current=rows.filter(r=>r.current)
 const changed=current.filter(r=>r.new||!matched(r))
 const past=rows.filter(r=>r.historical&&r.active)
 const candidates=tab===1?past:tab===2?[...current].sort((a,b)=>Number(matched(a))-Number(matched(b))):changed.length?changed:current
 const queue=candidates.filter(r=>(!filter||filter===r.policy)&&[r.ipc,r.material,r.markup_version_id,r.seller_entity,lane(r),r.billing_id].join(' ').toLowerCase().includes(query.trim().toLowerCase()))
 const inbox=requests.filter(r=>complete(r)===done)
 const req=inbox.find(r=>r.workflow_id===selected)||inbox.find(r=>r.workflow_id===item?.workflow_id)||inbox.find(r=>item?.billing_id&&r.summary?.includes('['+item.billing_id+']'))||inbox[0]
 const linked=(x:Row)=>{
  const ref=x.summary?.match(/^\[([^\]]+)\]/)?.[1]
  return ref?rows.find(r=>r.billing_id===ref):rows.find(r=>r.ipc===x.material_id)
 }
 const row=tab===3?(req&&linked(req)):queue.find(r=>r.key===selected)||queue.find(r=>r.billing_id===item?.billing_id)||queue.find(r=>r.markup_version_id===item?.markup_version_id)||queue.find(r=>r.ipc===item?.ipc)||queue[0]
 const count=current.filter(r=>!r.reviewed&&(r.new||!matched(r))).length
 const choose=(key:string)=>{select(key);open('');tell('');write('')}
 const visit=(id:string,index=0,batch=false)=>{
   if(row)pick({ipc:row.ipc,material:row.material,markup_version_id:row.markup_version_id,billing_id:row.billing_id,batch_id:batch?row.stock[0]?.batch_id||row.batch_id:row.batch_id,seller_entity:row.seller_entity,buyer_entity:row.buyer_entity,posting_date:row.billing_date,previous_markup:row.previous_markup,current_markup:row.current_markup,pricing_group:row.pricing_group})
   go(id,index)
 }
 const source=(title:string)=><button onClick={()=>open('source')}>{title}</button>
 const primary=(label:string,action:()=>void)=><button className="tp-primary" onClick={action}>{label}{arrow}</button>
 const searchBox=<label className="tp-search"><Search size={19}/><input aria-label="Search pricing records" value={query} onChange={e=>search(e.target.value)} placeholder={['Search material or supplier','Search material or revision','Search material, IPC or supplier'][tab]}/></label>
 const badge=(r:Row)=><span className={'tp-badge '+(matched(r)?'good':'caution')}>{matched(r)?<CheckCircle2/>:<AlertCircle/>}{r.policy}</span>
 const group=(r:Row)=><button key={r.key} aria-pressed={r.key===row?.key} onClick={()=>{choose(r.key);pick({ipc:r.ipc,material:r.material,billing_id:r.billing_id,markup_version_id:r.markup_version_id,batch_id:r.batch_id,seller_entity:r.seller_entity,buyer_entity:r.buyer_entity})}}>
  <div><h4>{name(r)}</h4>{tab===2?<>{badge(r)}<small>{lane(r)}</small></>:tab===1?<small>{fmt(r.valid_from)} revision · {place(r.seller_entity)}</small>:<>
   <small>{lane(r)} · {r.reviewed?'Reviewed':!matched(r)?'Policy review required':r.label}</small>
   <b>{r.before&&money(r.before.total,r)+' → '}{unit(r.after?.total,r)}</b></>}</div><ChevronRight size={19}/></button>
 const correction=(r:Row)=>requests.find(x=>!complete(x)&&linked(x)?.billing_id===r.billing_id)
 const openCount=requests.filter(x=>!complete(x)).length
 return <div className={'tp tp-tab'+tab}>
 {errorBox}{message&&<div className="tp-note good" role="status">{message}</div>}
 <div className="tp-tools">
 {tab===0&&<h3>{count?count+' change'+(count===1?'':'s')+' need'+(count===1?'s':'')+' review':changed.length?'All changes reviewed':'No new changes · '+current.length+' current records'}</h3>}
 {tab===1&&<div className="tp-note"><Info/>{past.length} earlier revisions with current activity</div>}
 {tab!==3&&searchBox}
 {tab===2&&<label className="tp-filter"><Filter size={18}/><select aria-label="Policy status" value={filter} onChange={e=>change(e.target.value)}><option value="">Policy status</option>{['Policy matched','Missing applicable policy','Needs validation'].map(x=><option key={x}>{x}</option>)}</select></label>}
 {tab===3&&<><h2>{openCount} open request{openCount===1?'':'s'}</h2><div className="tp-switch">{['Open','Completed'].map((s,i)=><button key={s} aria-pressed={done===!!i} onClick={()=>{finish(!!i);choose('')}}>{s}</button>)}</div></>}
 </div>
 <div className="tp-grid">
 <aside className="tp-queue">
 <h3>{[changed.length?'Change queue':'Current pricing','Active revisions',current.some(x=>!matched(x))?'Needs validation':'Policy validation','Request inbox'][tab]}</h3>
 {tab!==3?queue.map(group):inbox.map(r=><button aria-pressed={r.workflow_id===req?.workflow_id} key={r.workflow_id} onClick={()=>{choose(r.workflow_id);pick({workflow_id:r.workflow_id,ipc:r.material_id,billing_id:linked(r)?.billing_id})}}><FlaskConical size={21}/><div><h4>{linked(r)?.material||r.material_id}</h4><small>{r.workflow_id}</small></div><span className={'tp-badge '+(done?'good':'caution')}>{state(r)}</span></button>)}
 {!(tab===3?inbox:queue).length&&<p>No matching records.</p>}
 {tab===1&&<details><summary>Revisions without current activity</summary>{rows.filter(r=>r.historical&&!r.active).map(r=><p key={r.key}>{name(r)} · {fmt(r.valid_from)} · {r.markup_version_id}</p>)}<p>Absence of physical activity alone does not prove financial resolution.</p></details>}
 </aside>
 <article className="tp-detail">
 {tab!==3&&row&&<>
 <h2>{name(row)}</h2>
 <div className="tp-meta"><span>{tab===1?fmt(row.valid_from)+' markup revision':'IPC '+row.ipc}</span><span>{lane(row)}</span>{tab===0&&<span>Effective date · {fmt(row.valid_from,true)}</span>}</div>
 {tab===0&&<>
 {!row.new&&row.historical&&row.active&&<button className="tp-link" onClick={()=>visit('policies',1)}>Earlier revision · Inspect current activity {arrow}</button>}
 <Comparison row={row}/>
 <div className="tp-policy"><b>Approved policy status</b>{badge(row)}<button className="tp-link" onClick={()=>visit('policies',2)}>View policy</button></div>
 <div className="tp-actions">{primary('Trace financial impact',()=>visit('impact',2))}{source('Review source evidence')}
 <button className="tp-link" onClick={()=>visit('inventory',2,true)}>Investigate inventory</button>
 {!review&&<button className="tp-link" disabled={busy||row.reviewed||!matched(row)} onClick={()=>save(async()=>{await v1Api.reviewPricing(row.key,period,country);select(row.key);tell('Review recorded for '+row.billing_id)})}>{row.reviewed?'Reviewed':'Mark reviewed'}</button>}</div>
 </>}
 {tab===1&&<>
 <div className="tp-policy"><span className="tp-badge"><CalendarDays/>Reporting month · {fmt(period)}</span><span className="tp-badge rose"><Tag/>Policy revision · {fmt(row.valid_from)}</span></div>
 <h3>Historical timeline</h3>
 <div className="tp-timeline">{[[row.original?fmt(row.original.date):'Prior price',unit(row.original?.total,row)],[fmt(row.valid_from),unit(row.after?.total,row)],[fmt(period),'Activity continues']].map(([label,v],i)=><div key={i}><b>{label}</b><small>{v}</small></div>)}</div>
 <h3>Where the impact remains</h3>
 <div className="tp-path">
 <button className="good" onClick={()=>visit('inventory',2,true)}><Box/><span>Remaining stock<small>{row.stock.length} stock record{row.stock.length===1?'':'s'}</small></span></button>{arrow}
 <button className="caution" onClick={()=>visit('variance',1)}><Factory/><span>In production<small>{row.orders.length} linked order{row.orders.length===1?'':'s'}</small></span></button>{arrow}
 <button className="rose" onClick={()=>visit('cogs')}><Package/><span>Sold products<small>{row.sold.length} linked invoice{row.sold.length===1?'':'s'}</small></span></button>
 </div>
 <div className="tp-note grey"><Info/>Review linked activity before concluding that financial exposure has cleared.</div>
 <div className="tp-actions">{primary(row.stock.length?'Inspect remaining stock':'Inspect movements',()=>visit('inventory',2,true))}<button onClick={()=>visit('impact')}>Trace downstream impact</button>{source('View revision evidence')}</div>
 </>}
 {tab===2&&<>
 <div className={'tp-note '+(matched(row)?'good':'caution')}><AlertCircle/><div><b>{row.policy}</b><small>{matched(row)?'The approved policy matches the billed route and effective date.':'Keep affected results provisional until the policy owner confirms the applicable rule.'}</small></div></div>
 <h3>Review checklist</h3>
 {['Material and entity mapping','Pricing group and sales organization','Effective-dated markup','Pricing precedence'].map((x,i)=><div className="tp-check" key={x}>{row.checks[i]?<CheckCircle2 className="good"/>:<AlertCircle className="caution"/>}{x}<span className={'tp-badge '+(row.checks[i]?'good':'caution')}>{row.checks[i]?'Matched':i===3?'Unresolved':'Check source'}</span></div>)}
 <h3>Policy resolution</h3>
 <div className="tp-resolution"><ol>{['Material-specific rule','Pricing group rule','Approved route default'].map((x,i)=><li className={row.level===i+1?'good':''} key={x}><span>{i+1}</span>{x}</li>)}</ol><span className="tp-badge">{row.rule||row.resolution||'No eligible rule'}</span></div>
 <div className="tp-actions">{!review&&(correction(row)?primary('View open request',()=>{visit('policies',3)}):primary('Raise correction request',()=>open('create')))}{source('View source records')}<small>Only the policy owner can approve changes.</small></div>
 </>}
 </>}
 {tab===3&&req&&<>
 <h2>{req.title}</h2><div className="tp-meta"><span>{req.workflow_id} · {row?name(row):req.material_id}</span><span>{row?lane(row):place(req.country)}</span><span>Submitted {fmt(req.created_at,true)}</span></div>
 <div className="tp-steps">{['Created','Submitted','Policy owner review','Decision'].map((label,i)=><div key={label} className={i<2||done||i===2&&req.tax_validated?'passed':i===(req.tax_validated?3:2)?'now':''}><i><Check size={15}/></i>{label}</div>)}</div>
 <div className="tp-entry"><FileText/><div><h4>Requested correction</h4>{req.summary}</div></div>
 <div className="tp-entry"><User/><div><h4>Assigned role</h4>{req.current_owner_role}</div></div>
 <div className="tp-entry"><Paperclip/><div><h4>Relevant evidence</h4>{row&&source('View source evidence')}{req.comments?.filter((c:Row)=>c.action!=='HANDOFF_CREATED').map((c:Row)=><p key={c.comment_id}>{c.actor_name} · {c.comment_text}</p>)}</div></div>
 <div className={'tp-note '+(done?'grey':'caution')}><Info/>{state(req)} · {done?'Review the decision before recalculation.':'Continue independent investigations while review is pending.'}</div>
 <div className="tp-actions">{primary('Return to investigation',()=>visit('policies',2))}{!done&&<button onClick={()=>open('add')}>Add evidence</button>}</div>
 </>}
 {!(tab===3?req:row)&&<div className="tp-empty"><Info/><h3>{tab===3?'No '+(done?'completed':'open')+' requests':'No matching records'}</h3><p>{tab===3?'Select a material in TP Master Data to raise a correction request.':'Try another material, reporting period or filter.'}</p>{primary(tab===2?'View previous months':'Open TP Master Data',()=>go('policies',tab===2?1:2))}</div>}
 </article>
 </div>
 {panel&&<dialog className="tp-dialog" ref={el=>{if(el&&!el.open)el.showModal()}} onCancel={()=>open('')}>
 <button aria-label="Close" className="tp-close" onClick={()=>open('')}><X/></button>
 <h2>{panel==='source'?'Source evidence':panel==='create'?'Raise correction request':'Add evidence'}</h2>
 {row&&<p>{name(row)} · {lane(row)} · {row.billing_id}</p>}
 {panel==='source'&&row?<Source row={row}/>:<form onSubmit={e=>{e.preventDefault();const note=text.trim();if(!note)return
 save(async()=>{
  if(panel==='create'){
   if(!row)throw Error('Select a billing record first.')
   const result=await v1Api.workflowHandoff({workflow_type:'PRICING_CORRECTION',title:matched(row)?'Review approved markup':row.policy,target_role:'Transfer Pricing / Tax Specialist',period,country:row.buyer_entity.replace('DEMO-E-',''),material_id:row.ipc,summary:'['+row.billing_id+'] '+note})
   pick({ipc:row.ipc,billing_id:row.billing_id,markup_version_id:row.markup_version_id,workflow_id:result.workflow_id})
   go('policies',3)
  }else{await v1Api.workflowAct(req.workflow_id,'COMMENT',note);tell('Evidence added to '+req.workflow_id)}
 })}}>
 <label>{panel==='create'?'Requested correction and supporting document reference':'Evidence note or source document reference'}<textarea required maxLength={1200} value={text} onChange={e=>write(e.target.value)}/></label>
 {errorBox}<button className="tp-primary" disabled={!text.trim()||busy}>{busy?'Saving…':panel==='create'?'Submit to policy owner':'Save evidence'}</button></form>}
 </dialog>}
 </div>
}


