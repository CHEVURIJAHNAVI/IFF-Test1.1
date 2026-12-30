import React from 'react'
import {renderToStaticMarkup} from 'react-dom/server'
import {describe,expect,it} from 'vitest'
import {AppSidebar} from './components/shell/AppSidebar'
import {labels,tabsFor} from './Journey'

describe('Finance workspace contract',()=>{
 it('has the approved 12 workspaces and 37 internal tabs',()=>{
   expect(Object.keys(labels)).toHaveLength(12)
   expect(Object.keys(tabsFor)).toEqual(Object.keys(labels))
   expect(Object.values(tabsFor).flat()).toHaveLength(37)
   expect(tabsFor.overview).toEqual([])
 })
 for(const page of Object.keys(labels)){
   it('reveals the authorized workspace '+page,()=>{
     const html=renderToStaticMarkup(<AppSidebar finance roleLabel="Finance Analyst"
      navigation={[{page_id:page,group:'Test',label:labels[page]}]} activePage={page} onNavigate={()=>{}}
      canUseAi={false} onOpenAi={()=>{}} collapsed={false} mobileOpen={false}
      onCloseMobile={()=>{}} scopeLabel="Global"/>)
     expect(html).toContain('aria-current="page"')
     expect(html).not.toContain('AI Assistant')
     expect(html).not.toContain('Financial Close')
   })
 }
})

