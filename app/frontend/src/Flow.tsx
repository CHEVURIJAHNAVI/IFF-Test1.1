import {useState,useEffect} from 'react'
import {v1Api} from './services/v1Api'
import './flow.css'

type Row=Record<string,any>
const num=(n:number)=>n.toLocaleString('en-US',{maximumFractionDigits:6})
function Graph({data,focus,select,up,toggle}:any){
 const [zoom,setZoom]=useState(1)
 const nodes:Row[]=data.nodes, links:any[]=data.links
 const seen=new Set([focus])
 if(up) for(let n of nodes) for(let [a,b] of links) if(seen.has(b))seen.add(a)
 const shown=nodes.filter(n=>!up||seen.has(n.id))
 const levels:Row={}
 for(let n of shown)levels[n.id]=0
 for(let n of shown)for(let [a,b] of links)if(a in levels&&b in levels)levels[b]=Math.max(levels[b],levels[a]+1)
 const max=Math.max(...Object.values(levels))
 const pos:Row={}
 const height=Math.max(410,...shown.map(n=>shown.filter(m=>levels[m.id]===levels[n.id]).length*120))
 for(let level=0;level<=max;level++){
  const col=shown.filter(n=>levels[n.id]===level)
  col.forEach((n,i)=>pos[n.id]=[(up?max-level:level)*174+4,height*(i+.5)/col.length])
 }
 const width=(max+1)*174
 return <section className="pfCard"><div className="pfRow"><div><button className={!up?'fill':''} onClick={()=>toggle(false)}>Downstream</button> <button className={up?'fill':''} onClick={()=>toggle(true)}>Upstream</button></div><div><button aria-label="Zoom out" onClick={()=>setZoom(Math.max(.7,zoom-.1))}>−</button> <button aria-label="Zoom in" onClick={()=>setZoom(Math.min(1.6,zoom+.1))}>+</button></div></div>
 <div className="pfScroll"><div style={{position:'relative',width,height,zoom} as any}>
 <svg width={width} height={height} aria-hidden="true"><defs>{['#838388','#791336'].map((c,i)=><marker id={'end'+i} key={c} markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto"><path fill={c} d="M0 0L6 3L0 6Z"/></marker>)}</defs>
 {links.map(([a,b,on])=>{
 if(!pos[a]||!pos[b])return null
 const [x,y]=pos[up?b:a],[u,v]=pos[up?a:b]
 return <path key={a+b} d={`M${x+146} ${y} C${x+167} ${y} ${u-20} ${v} ${u} ${v}`} stroke={on?'#791336':'#838388'} strokeWidth="2" markerEnd={'url(#end'+Number(on)+')'} fill="none"/>
 })}</svg>
 {shown.map(n=><button key={n.id} className={'pfNode '+(n.affected?'hot ':'')+(n.id===focus?'chosen':'')} style={{left:pos[n.id][0],top:pos[n.id][1]}} onClick={()=>select(n.id)}><small>{n.site?.country} · {n.kind}</small>{n.name}</button>)}</div></div>
 <small> <b style={{color:'#791336'}}>━━ Affected flow</b>　 ━━ Other inputs　 ·　{up?'Tracing sources of the selected node':'Select a node to inspect its evidence'}</small></section>
}

function Records({rows}:any){
 return <div className="pfRecords">{rows.map((r:Row,i:number)=><details key={i}><summary>{r.batch} · {num(r.equivalent)} kg eq.</summary>
 {['receipt','movements','orders','stock','transit','sales'].map(key=>[r[key]].flat().filter(Boolean).map((o:Row,j:number)=><details key={key+j}><summary>{key} · {o.movement_type||o.order_id||o.po_id||o.billing_id||o.shipment_id||o.snapshot_id}</summary>
 {Object.entries(o).filter(([,v])=>v!==''&&v!=null).map(([k,v])=><div className="pfRow" key={k}><span>{k.replace(/_/g,' ')}</span><b>{v}</b></div>)}</details>))}</details>)}</div>
}

export function Flow({item,pick,go,tab,period,country,currency,review}:any){
 const [data,set]=useState<any>(),[err,error]=useState(''),[query,search]=useState(''),[options,list]=useState<Row[]>(),[issues,load]=useState<Row[]>([])
 const [dialog,open]=useState(''),[note,write]=useState(''),[busy,wait]=useState(false)
 const [closed,fold]=useState<number[]>([]),[qty,amount]=useState('100')
 const state=item?.flow||{}
 const batch=item?.batch_id||''
 function save(change:Row){
 const next={...state,tab,...change}
 pick({...item,flow:{...next,product:data?.boms[next.bom||0]?.ipc}})
 }
 function choose(k:string,flow:Row={}){pick({...((k===batch)?item:{}),batch_id:k,flow});open('');search('');list(undefined);fold([]);go('impact',flow.tab||0)}
 useEffect(()=>{
 let live=true
 set(undefined);error('')
 v1Api.traceFlow({period,country,currency,batch}).then(d=>{if(live){set(d)
 pick({...item,...d.root,material:d.material,flow:{...state,tab}})}}).catch(e=>live&&error(String(e)))
 v1Api.listExceptions(period).then(r=>live&&load(r.filter(x=>x.detail?.includes('Flow ref ')))).catch(e=>live&&error(String(e)))
 return ()=>{live=false}
 },[batch,period,country,currency])
 useEffect(()=>{if(data&&state.tab!==tab)save({tab})},[tab])
 useEffect(()=>{
 let live=true
 list(undefined)
 if(!query.trim())return
 const t=setTimeout(()=>v1Api.traceFlow({period,country,currency,search:query}).then(d=>live&&list(d.options)).catch(e=>live&&error(String(e))),300)
 return ()=>{live=false;clearTimeout(t)}
 },[query,period,country,currency])
 const selector=<div><input type="search" value={query} onChange={e=>search(e.target.value)} placeholder="Find material, product, batch, order or transaction"/>
 {(query||dialog==='select')&&<div className="pfOptions">{(query?options:data?.options)?.map((o:Row)=><button key={o.batch} onClick={()=>choose(o.batch,{target:o.target})}><b>{o.material}</b> · {o.batch} · {o.plant} · {o.date} {o.used?'· Production':''}</button>)}{query&&(!options?'Finding related receipts…':!options.length?'No linked receipts found.':'')}</div>}
 {dialog==='select'&&issues.map(x=><button key={x.exception_id} onClick={()=>{const [k,t,b,l,n,u]=x.detail.split('Flow ref ').pop().split('|');choose(k,{tab:+t,bom:+b,line:+l,node:n,up:u==='true'})}}>Resume · {x.title} · {x.status}</button>)}</div>
 if(!data)return <div className="pf">{err||'Tracing batch movements…'}{err&&selector}</div>
 const {root:r,nodes,totals:t,evidence,boms,gaps,delta}=data
 const money=(n:number)=>new Intl.NumberFormat('en-US',{style:'currency',currency:data.currency,maximumFractionDigits:2}).format(n)
 const impact=(q:number)=>delta==null?'Provisional':money(q*delta)
 const selected=nodes.find((n:Row)=>n.id===state.node)||nodes.find((n:Row)=>n.batches.includes(state.target)&&n.affected)||nodes.find((n:Row)=>n.kind==='SEMI'&&n.affected)||nodes[0]
 const bom=boms[state.bom]||boms.find((b:Row)=>b.ipc===selected?.ipc&&b.plant===selected?.plant)||boms[0], lines:Row[]=bom?.lines||[]
 const idx=state.line??lines.findIndex(l=>l.child_ipc===r.ipc), line=lines[idx]||lines[0]
 const actions=(page:string,label:string,index=0)=><button className="link" onClick={()=>go(page,index)}>{label} →</button>
 const linked=issues.filter(x=>x.detail.includes('Flow ref '+batch+'|'))
 const orders:Row[]=Array.from(new Map<string,Row>(evidence.flatMap((e:Row)=>e.orders.map((o:Row)=>[o.order_id,o]))).values())
 const orderLinks=<details><summary>Affected orders ({orders.length})</summary>{orders.map(o=><div className="pfRow" key={o.order_id}><span>{o.output_ipc} · {o.plant_id} · {o.finish_ts.slice(0,10)}</span><button className="link" onClick={()=>{save({order:o.order_id,input:o.component_ipc});go('variance',1)}}>{o.order_id} →</button></div>)}</details>
 const gap=<div className={'pfNotice '+(gaps.length?'warn':'')}><b>{gaps.length?gaps.length+' evidence issue(s)':'Receipt balance verified'}</b> <button className="link" onClick={()=>open('gap')}>{linked.length?'Review exceptions':gaps.length?'Review gap':'Raise exception'}</button></div>
 const sources=<button className="link" onClick={()=>open('records')}>View batches & transactions</button>
 const exposure=<button className="fill" onClick={()=>go('impact',2)}>View financial exposure →</button>
 async function raise(){
 wait(true);error('')
 try{
 await v1Api.createException({period,category:'OTHER',severity:'HIGH',title:'Product flow · '+data.material+' · '+batch,owner_role:'ROLE-REVIEW',
 detail:[note,...gaps,selected?.name,bom?.name,bom?.alternative,line?.bom_id,'Flow ref '+[batch,tab,Math.max(0,boms.indexOf(bom)),idx,selected?.id,!!state.up].join('|')].filter(Boolean).join('\n')})
 load((await v1Api.listExceptions(period)).filter(x=>x.detail?.includes('Flow ref ')));open('');write('');go('exceptions')
 }catch(e){error(String(e))}finally{wait(false)}
 }
 const path:Row[]=[]
 for(const l of lines){
 path.length=l.depth-1
 path.push(l)
 if(l===line)break
 }
 const stage=(label:string,q:number,color:string)=><button style={{background:color}} onClick={()=>open('records')}>{label}<strong>{num(q)} kg eq.</strong>{impact(q)}</button>
 let hidden=Infinity
 return <div className="pf">
 <div className="pfRow pfCard"><span><b>{data.material}</b>　·　{r.ipc}　·　{r.seller_entity||r.seller_partner} → {r.buyer_entity||r.buyer_plant}　·　<b>{delta==null?'Policy unavailable':(delta>0?'+':'')+money(delta)+'/kg'}</b>　·　{batch}</span><button className="link" onClick={()=>open('select')}>Change selection</button></div>
 {err&&<p role="alert">{err}</p>}
 {tab===0&&<>{dialog!=='select'&&selector}
 {selected?<div className="pfGrid"><Graph data={data} focus={selected.id} select={(node:string)=>{const b=boms.findIndex((x:Row)=>x.ipc===nodes.find((n:Row)=>n.id===node).ipc);save({node,...(b>=0?{bom:b,line:undefined}:{})})}} up={state.up} toggle={(up:boolean)=>save({up})}/>
 <section className="pfCard pfStack"><h2>{selected.name}</h2><p>{selected.ipc} · {selected.kind}<br/>{selected.plant} · {selected.site?.entity_id}</p>
 <b>Originating transaction</b><p>{r.po_id} · {r.receipt_date}<br/>{r.seller_plant||r.seller_partner} → {r.buyer_plant}</p>
 {actions('policies','Pricing policy',2)}
 <b>Affected finished products</b>{nodes.filter((n:Row)=>n.kind==='FG'&&n.affected).map((n:Row)=><button className="link" key={n.id} onClick={()=>save({node:n.id,bom:boms.findIndex((x:Row)=>x.ipc===n.ipc&&x.plant===n.plant),line:undefined})}>{n.name} · {n.site?.country}</button>)}
 <small>{selected.batches.join(' · ')}</small>{sources}{gap}{exposure}<button onClick={()=>go('impact',1)}>Explore BOM</button></section></div>:<>{gap}{sources}</>}</>}
 {tab===1&&<>{bom&&line?<><div className="pfRow"><label>Finished flavor / effective plant<select value={bom.ipc+bom.plant} onChange={e=>{fold([]);save({bom:boms.findIndex((b:Row)=>b.ipc+b.plant===e.target.value),line:undefined})}}>{boms.map((b:Row,i:number)=>boms.findIndex((x:Row)=>x.ipc===b.ipc&&x.plant===b.plant)===i&&<option key={i} value={b.ipc+b.plant}>{b.name} · {b.plant}</option>)}</select></label>
 <label>Revision / alternative<select value={boms.indexOf(bom)} onChange={e=>{fold([]);save({bom:+e.target.value,line:undefined})}}>{boms.map((b:Row,i:number)=>b.ipc===bom.ipc&&b.plant===bom.plant&&<option key={i} value={i}>{b.lines[0]?.revision} · Alt {b.alternative}</option>)}</select></label><span>Effective on {data.date}</span></div>
 <div className="pfGrid halves"><section className="pfCard"><h3>{bom.name} · 1 kg</h3>
 {lines.map((l,i)=>{
 if(l.depth>hidden)return null
 hidden=closed.includes(i)?l.depth:Infinity
 const branch=lines[i+1]?.depth>l.depth
 return <div key={i} style={{paddingLeft:l.depth*13}} className={'pfTree '+(l===line?'chosen':'')}>{branch&&<button aria-expanded={!closed.includes(i)} onClick={()=>fold(closed.includes(i)?closed.filter(v=>v!==i):[...closed,i])}>{closed.includes(i)?'›':'⌄'}</button>}<button onClick={()=>save({line:i})}>{l.name} <span>{num(l.child_qty)} {l.child_uom}</span></button></div>
 })}</section>
 <section className="pfCard pfStack"><h2>{line.name}</h2><p>{line.child_ipc} · {line.plant_id} · {line.revision} · Alt {line.alternative}</p>
 <label>Finished output (kg)<input type="number" min="0" value={qty} onChange={e=>amount(e.target.value)}/></label>
 <h3>Contribution to finished flavor</h3><div className="pfMath">{path.map(l=>num(l.rate)).join(" × ")} = {num(line.quantity)} kg per kg finished product<br/>{num(Math.max(0,+qty))} kg × {num(line.quantity)} = {num(line.quantity*Math.max(0,+qty))} kg<br/>{line.child_ipc===r.ipc?impact(line.quantity*Math.max(0,+qty))+' estimated embedded TP impact':line.cost?num(line.cost.unit_cost*line.quantity*Math.max(0,+qty))+' '+line.cost.currency+' standard component cost':'No standard cost available'}</div>
 <details open><summary>Yield, scrap & unit conversion</summary>{num(line.child_qty)} {line.child_uom} per {line.parent_batch_qty} {line.parent_uom} · Yield {num(line.yield_fraction*100)}% · Scrap {num(line.scrap_fraction*100)}%<br/>Adjusted input per parent = {num(line.rate)} kg</details>
 <details><summary>Cost estimate & source evidence</summary>{line.bom_id} · Line {line.line_no}<br/>{line.valid_from} to {line.valid_to} (exclusive)<br/>{line.cost?line.cost.estimate_id+' · '+line.cost.unit_cost+' '+line.cost.currency+'/'+line.cost.uom:'No matching cost estimate'}</details>{sources}</section></div></>:<section className="pfCard">No finished output with an effective BOM is linked to this receipt. Check stock or select a consumed batch.</section>}
 <div className="pfRow">{gap}{exposure}</div>{orderLinks}</>}
 {tab===2&&<><section className="pfCard pfStack"><h2>Where the TP impact is today</h2><p>{num(r.qty)} {r.uom} affected receipt × {impact(1)}/kg = <b>{impact(r.qty)} estimated exposure</b></p>
 <div className="pfRow pfNotice warn"><b>{r.qty?num(100*(1-t.gap/r.qty)):0}% linked to lifecycle outcomes　·　{num(t.gap)} kg / {impact(t.gap)} untraced</b><button className="link" onClick={()=>open('gap')}>Inspect evidence gap</button></div>
 <div className="pfStages">{stage('Received',r.qty,'#fff5f8')}→<div>{stage('Remaining stock',t.raw,'#fff0d7')}{stage('Goods in transit',t.transit,'#eef5fc')}{stage('Production outcomes',t.sold+t.unsold,'#f4f4f6')}</div>→<div>{stage('Unsold output',t.unsold,'#f7f2e7')}{stage('Sold output',t.sold,'#e1f1ed')}{stage('Unresolved lineage',t.gap,'#fae6eb')}</div></div>
 <small>Root ingredient equivalents, allocated by actual batch share. Production outcomes include sold and unsold output. Unresolved quantities are separate.</small></section>
 <section className="pfCard"><h2>Next actions</h2>{orderLinks}
 {[[...new Set(evidence.flatMap((e:Row)=>e.orders.map((o:Row)=>o.order_id)))].length+' production orders','Sold output','Stock and unsold output','Goods in transit','Bearing entity','Untraced movement'].map((label,i)=><div className="pfAction" key={label}>{label} → {[actions('variance','Manufacturing Variance',1),actions('cogs','Standard COGS'),actions('inventory','Inventory & GIT'),actions('inventory','Shipments',1),actions('country','Impact Allocation',1),<button className="link" onClick={()=>open('gap')}>Raise exception</button>][i]}</div>)}
 <div className="pfRow">{sources}{actions('forecast','Forecast')}{actions('optimization','Flow Optimization')}{actions('reconciliation','Reconciliation')}</div></section></>}
 {dialog&&<div className="pfShade" onKeyDown={e=>e.key==='Escape'&&open('')}><section role="dialog" aria-modal="true" className="pfCard pfStack"><div className="pfRow"><h2>{{records:'Transaction evidence',gap:'Lineage review',select:'Select or resume investigation'}[dialog]}</h2><button autoFocus onClick={()=>open('')}>Close</button></div>
 {dialog==='select'?selector:dialog==='records'?<><p>{r.policy_id} · {r.markup_version_id} · {r.approval_status}<br/>Base {r.underlying_cost_per_kg} {r.currency}/kg × ({r.current_markup} − {r.previous_markup})</p><Records rows={[...evidence].sort((a,b)=>Number(b.node===selected?.id)-Number(a.node===selected?.id))}/></>:<>{gaps.map((g:string)=><p key={g}>{g}</p>)}{gap}{linked.map(x=><p key={x.exception_id}>{x.title} · {x.status}</p>)}{actions('exceptions','Exceptions')}
 {!review&&<><textarea placeholder="Describe missing evidence or the correction needed" value={note} onChange={e=>write(e.target.value)}/><button disabled={busy||!note.trim()} className="fill" onClick={raise}>Raise exception</button></>}{err}</>}</section></div>}
 </div>
}
