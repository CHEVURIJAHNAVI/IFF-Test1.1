import React from 'react'
import {renderToStaticMarkup} from 'react-dom/server'
import {it,expect} from 'vitest'
import {AnalystHome} from './AnalystHome'
function view(overrides: Record<string,unknown>={}){
 const data={history:{variance:[],cogs:[],inventory:[]},runs:[],issues:[],events:[],receipts:[],mfr:0,blocks:0,extra:{finance:{display_tp:48600,display_cogs:72400}},reserve:18200,...overrides}
 return renderToStaticMarkup(<AnalystHome data={data} period="2025-12" country="ID" currency="USD" go={()=>{}} pick={()=>{}} evidence={()=>null}/>)
}
it('renders four distinct dashboard panels with compact amounts',()=>{
 const html=view()
 expect(html.match(/<section>/g)).toHaveLength(4)
 for(const label of ['Needs your attention','My normalization progress','Financial impact overview','Reporting &amp; data readiness','$48.6k','$72.4k','$18.2k','Pending refresh','Indonesia'])expect(html).toContain(label)
})
it('reflects actual source and task status instead of a fixed example',()=>{
 const html=view({mfr:80,blocks:1,issues:[{severity:'CRITICAL',status:'OPEN',title:'Source conflict'}],reserve:null})
 expect(html).toContain('Source conflict')
 expect(html).toContain('Available')
 expect(html).toContain('Unavailable')
 expect(html).not.toContain('Pending refresh')
 expect(html).not.toContain('Validated')
})
