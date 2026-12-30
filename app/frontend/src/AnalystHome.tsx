import React, {useState} from 'react'
import {AlertTriangle,ArrowRight,Clipboard,RefreshCw,CheckCircle2,Clock,AlertCircle,Info,FileText,Database,Target} from 'lucide-react'
import './analyst.css'

type RecordData=Record<string,any>
export const geography:Record<string,string>={ALL:'All countries',ID:'Indonesia',NL:'Netherlands',TH:'Thailand',PH:'Philippines',US:'United States'}
const friendly=(id:string)=>geography[id?.replace('DEMO-E-','')]||id
const readable=(s:string)=>s.toLowerCase().replace(/_/g,' ').replace(/^./,x=>x.toUpperCase())
function display(value:unknown,currency:string,compact=true){
 if(value==null||!Number.isFinite(Number(value)))return 'Unavailable'
 return new Intl.NumberFormat('en-US',{style:'currency',currency,notation:compact?'compact':'standard',maximumFractionDigits:compact?1:2,minimumFractionDigits:0}).format(Number(value)).replace(/K$/,'k')
}
export function AnalystHome({data,go,pick,period,country,currency,evidence}:{data:RecordData;go:(page:string,tab?:number)=>void;pick:(record:any)=>void;period:string;country:string;currency:string;evidence:()=>React.ReactNode}){
 const [all,setAll]=useState(false),[details,toggle]=useState(false)
 const {history,receipts,mfr,blocks,issues,events}=data
 const latest=data.runs[0], impact=data.extra?.finance
 const month=new Date(period+'-01T00:00:00Z').toLocaleDateString('en-US',{month:'short',year:'numeric',timeZone:'UTC'})
 const areas=[
  {id:'variance',name:'Manufacturing variance',metric:'Manufacturing TP impact',amount:impact?.display_tp},
  {id:'cogs',name:'Standard COGS',metric:'Standard COGS TP impact',amount:impact?.display_cogs},
  {id:'inventory',name:'Inventory & GIT',metric:'Inventory & GIT TP exposure',amount:data.reserve}
 ].map(a=>{
  const row=history[a.id]?.[0]
  const pending=a.id==='inventory'&&!mfr
  const valid=!pending&&!row?.stale_flag&&['APPROVED','VALIDATED'].includes(row?.status)
  const state=valid?'Validated':pending?'Awaiting refresh':row?.stale_flag?'Recalculate':row?.status?readable(row.status):'Review required'
  return {...a,state,valid,tone:valid?'green':pending?'grey':'gold',Icon:valid?CheckCircle2:pending?Clock:AlertCircle}
 })
 const tasks:{icon:typeof AlertTriangle;title:string;sub:string;reason:string;action:string;click:()=>void}[]=[]
 const returned=events.find((e:RecordData)=>['RETURN','REJECT'].includes(e.kind)&&e.subject===latest?.run_id)
 if(returned)tasks.push({icon:Clipboard,title:'Controller feedback received',sub:returned.subject,reason:returned.note,action:'Review feedback',click:()=>go('reports',2)})
 const receipt=receipts.find((r:RecordData)=>r.valid_from.startsWith(period))||receipts[0]
 const criticalSub=(issues.find((r:RecordData)=>r.severity==='CRITICAL'&&r.status==='OPEN')?.title||'Group reporting').replace(/\s*\([^)]*robust z=[^)]*\)/i,'')
 if(blocks)tasks.push({icon:AlertTriangle,title:blocks===1?'Critical issue blocks submission':blocks+' critical issues block submission',sub:criticalSub,reason:'Resolve the blocking exception before preparing the final package.',action:'Review issue',click:()=>go('exceptions')})
 if(receipt)tasks.push({icon:AlertTriangle,title:receipt.valid_from.startsWith(period)?'New transfer price change':'Earlier markup affects current receipts',sub:(receipt.material||receipt.ipc)+' · '+friendly(receipt.seller_entity)+' → '+friendly(receipt.buyer_entity),reason:'Check the pricing policy and trace the effect on stock and cost of sales.',action:'Review change',click:()=>{pick(receipt);go('policies',2)}})
 if(!areas[1].valid)tasks.push({icon:Clipboard,title:'COGS normalization needs review',sub:'Finished products · '+(history.cogs[0]?.active_phase||'Check applicable phase'),reason:'Confirm eligible products and the cost basis for monthly reporting.',action:'Review adjustment',click:()=>go('cogs')})
 if(!areas[2].valid)tasks.push({icon:RefreshCw,title:mfr?'Inventory exposure needs review':'Inventory refresh pending',sub:mfr?'MFR13 · '+mfr+' source rows':'MFR13 · Goods in transit unavailable',reason:'Check stock layers and goods in transit before finalizing TP exposure.',action:'View status',click:()=>go('inventory',mfr?0:1)})
 if(!areas[0].valid)tasks.push({icon:Clipboard,title:'Verify manufacturing variance',sub:'Process orders · '+month,reason:'Separate markup changes from operational cost differences.',action:'Review variance',click:()=>go('variance')})
 if(!blocks&&issues.some((r:RecordData)=>r.status==='OPEN'))tasks.push({icon:AlertTriangle,title:'Open exceptions',sub:'Group reporting',reason:'Review outstanding issues and their owners.',action:'Review issues',click:()=>go('exceptions')})
 const arrow=<ArrowRight size={17}/>
 return <div className="analyst">
  <div className="a-heading"><h1>Analyst Workspace</h1><div><b>Deadline not set</b><span>Data checked {data.checked} UTC</span></div></div>
  <section><div className="a-title"><h2>Needs your attention</h2><span>{tasks.length} {tasks.length===1?'task':'tasks'}</span>{tasks.length>3&&<button aria-expanded={all} onClick={()=>setAll(!all)}>{all?'Show less':'View all'}</button>}</div>
   {(all?tasks:tasks.slice(0,3)).map(({icon:Icon,...task})=><div className="a-task" key={task.title}>
    <Icon size={26}/><div><h3>{task.title}</h3><span>{task.sub}</span></div><p>{task.reason}</p><button className="a-action" onClick={task.click}>{task.action}{arrow}</button>
   </div>)}
   {!tasks.length&&<p>No pending tasks for this period.</p>}
  </section>
  <section><h2>My normalization progress</h2><div className="a-cols a-progress">{areas.map(({id,name,state,tone,Icon})=><div key={id}>
   <Icon className={tone} size={26}/><div><h3>{name}</h3><span className={tone}>{state}</span></div>
   <button className="a-action" onClick={()=>go(id)}>{id==='cogs'&&state!=='Validated'?'Resume':'View'}{arrow}</button>
  </div>)}</div></section>
  <section><h2>Financial impact overview</h2><div className="a-cols a-impact">{areas.map(a=><div key={a.id}>
   <button onClick={()=>go(a.id)}>{a.metric}{arrow}</button>
   <div title={data.extra?display(a.amount,currency,false):undefined} className="a-money">{data.extra?display(a.amount,currency):'Loading…'}</div>
   <span className={'badge '+a.tone}>{a.valid?a.state:a.tone==='grey'?a.state:'Preliminary'}</span>
  </div>)}</div>
  <button className="a-note" aria-expanded={details} onClick={()=>toggle(!details)}><Info size={18}/>Impacts reflect different financial stages and cannot be added together.</button>
  {details&&evidence()}</section>
  <section><h2>Reporting &amp; data readiness</h2><div className="a-cols a-ready">
   <div><FileText/><div><h3>Monthly package</h3><span className="badge grey">{latest?.stale&&!latest?.approved_by?'Recalculate':latest?readable(latest.status):'Draft'}</span></div></div>
   <div><Database/><div><h3>MFR13</h3><span className={'badge '+(mfr?'green':'gold')}>{mfr?'Available':'Pending refresh'}</span></div></div>
   <div><Target/><div><h3>Next action</h3><span>{tasks[0]?.action||'Review package'}</span></div><button onClick={()=>go('reports')}>Open checklist{arrow}</button></div>
  </div></section>
  <div className="a-foot">Illustrative synthetic data · {friendly(country)} · {month}</div>
 </div>
}
