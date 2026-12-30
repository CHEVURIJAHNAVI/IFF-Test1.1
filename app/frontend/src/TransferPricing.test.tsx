import React from 'react'
import {it,expect} from 'vitest'
import {renderToStaticMarkup} from 'react-dom/server'
import {TransferPricing} from './TransferPricing'

const row={key:'k',current:true,new:true,historical:true,active:true,ipc:'X1',material:'Orange oil',buyer_entity:'DEMO-E-ID',seller_entity:'DEMO-E-NL',
 display_currency:'USD',uom:'KG',valid_from:'2025-07-01',billing_id:'IC1',checks:[true,true,true,true],policy:'Policy matched',
 before:{total:120,base:100,premium:20,date:'2025-06-01'},after:{total:150,base:100,premium:50,date:'2025-07-01'},
 stock:[{batch_id:'B1'}],orders:['ORDER1'],sold:[]}
const request={workflow_id:'CR1',status:'IN_REVIEW',material_id:'X1',title:'Confirm markup',summary:'[IC1] Verify policy'}
function render(tab:number,record=row,review=false,withRequest=tab===3){
 return renderToStaticMarkup(<TransferPricing initial={{records:[record],requests:withRequest?[request]:[]}} period="2025-12" country="ID" currency="USD" pick={()=>{}} go={()=>{}} tab={tab} review={review}/>)
}
it('compares billed amounts and identifies a pure markup change',()=>{
 const html=render(0)
 for(const label of ['Orange oil','$120/kg','$150/kg','+$30/kg','entirely from markup','Mark reviewed'])expect(html).toContain(label)
 expect(render(0,row,true)).not.toContain('Mark reviewed')
})
it('distinguishes earlier revisions from new billing changes',()=>{
 expect(render(0,{...row,new:false})).toContain('No new changes')
 for(const label of ['Historical timeline','July 2025','1 stock record','0 linked invoices'])expect(render(1)).toContain(label)
})
it('keeps missing rules provisional and routes corrections',()=>{
 const html=render(2,{...row,checks:[true,true,false,false],policy:'Missing applicable policy'})
 expect(html).toContain('provisional')
 expect(html).toContain('Raise correction request')
 expect(html.split('<article')[1]).not.toContain('Policy matched')
})
it('shows request context and permits evidence follow-up',()=>{
 for(const label of ['CR1','Confirm markup','Awaiting approval','Add evidence','Return to investigation'])expect(render(3)).toContain(label)
})

it('links to an existing correction instead of duplicating it',()=>{expect(render(2,row,false,true)).toContain('View open request')})

