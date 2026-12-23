import {useId, useState} from 'react'
import {ViewSelector} from './ViewSelector'
import {cashFlowModel, type Stream} from './cashFlowModel'
import type {SpendingReport} from './Spending'
import './cashSankey.css'

type Props = {
  report:Pick<SpendingReport,'transactions'|'budget_buckets'|'net_minor'>
  period:string
  money:(amount:number)=>string
  drill:(ids:number[],label:string)=>void
}

// Each side shares a single scale. Extra room around thin flows is label space only.
function layout(items:Stream[], total:number, incoming:boolean) {
  let offset = 0
  const nodes = items.map(item=>{
    const width = 162*item.amount/total
    const center = offset + width/2
    offset += width
    return {item,width,center,slot:Math.max(width+12,72),incoming}
  })
  return {nodes,height:nodes.reduce((h,n)=>h+n.slot,0)}
}

export function ribbon(x:number,y:number,toX:number,toY:number,w:number) {
  const mid=(x+toX)/2
  return `M${x} ${y} C${mid} ${y} ${mid} ${toY} ${toX} ${toY}
    v${w} C${mid} ${toY+w} ${mid} ${y+w} ${x} ${y+w} Z`
}

export function CashSankey({report,period,money,drill}:Props) {
  const uid = useId()
  const [expanded,setExpanded] = useState<string[]>([])
  const [unit,setUnit] = useState<'money'|'share'>('money')
  const [hover,setHover] = useState<string>()
  const model = cashFlowModel(report.transactions??[], report.budget_buckets??{}, expanded)
  const {total,sources,destinations,toggles} = model
  if (!total || model.net!==report.net_minor) return <section className="card">
    <h2>Where your money went</h2><p className="muted">{!total?'No net flows for these filters.':'The breakdown is unavailable for this selection.'}</p>
  </section>
  const sides = [layout(sources,total,true),layout(destinations,total,false)]
  const height = Math.max(226,...sides.map(s=>s.height))
  const nodes = sides.flatMap(side=>{
    let top = (height-side.height)/2
    return side.nodes.map((n,i)=>{
      const y=top+n.slot/2
      top+=n.slot
      const key=(n.incoming?'in':'out')+i
      const amount=money(n.item.amount)
      const ratio=n.item.amount/total*100
      const share=ratio<0.1?'<0.1%':Number(ratio.toFixed(1))+'%'
      const label=[n.item.group,n.item.name,amount,share+' of total flow'].filter(Boolean).join(' · ')
      return {...n,key,y,share,amount,label}
    })
  })
  const active = nodes.find(n=>n.key===hover)
  const open = (item:Stream)=>drill(item.ids,(item.tone==='surplus'||item.tone==='shortfall'?'Cash flow':item.name)+' · '+period)
  const detailed = toggles.length>0 && toggles.every(([key])=>expanded.includes(key))
  return <section className="card cash-sankey" aria-label="Cash flow Sankey">
    <div className="flow-head">
      <div><h2>Where your money went</h2><small>{period} · {money(total)} total flow</small></div>
      <div className="flow-controls">
        {!!toggles.length && <ViewSelector label="Flow detail" value={detailed?'detail':'simple'}
          options={[{value:'simple',label:'Simple'},{value:'detail',label:'Detailed'}]}
          onChange={mode=>setExpanded(mode==='detail'?toggles.map(([key])=>key):[])}
          onReselect={()=>{if(!detailed) setExpanded([])}} />}
        <ViewSelector label="Flow units" value={unit} onChange={setUnit}
          options={[{value:'money',label:'$'},{value:'share',label:'%'}]} />
      </div>
    </div>
    <div className="flow-titles"><span>Sources</span><span>Destinations</span></div>
    <div className="flow-plot" style={{height}}>
      <svg viewBox={`0 0 1000 ${height}`} preserveAspectRatio="none" aria-hidden="true">
        {nodes.map(({incoming,item,key,width,center,y,label})=>{
          const middle=(height-162)/2+center-width/2
          const edge=y-width/2
          const id=uid+key
          return <g key={key} data-flow={item.tone} className={active===undefined?'':active.key===key?'lit':'dim'}>
            <defs><linearGradient id={id} x1={incoming?'0%':'100%'} x2={incoming?'100%':'0%'}>
              <stop stopColor="currentColor" stopOpacity=".61"/><stop offset="1" stopColor="currentColor" stopOpacity=".25"/>
            </linearGradient></defs>
            <path d={ribbon(incoming?0:1000,edge,500,middle,width)} fill={`url(#${id})`}
              onMouseEnter={()=>setHover(key)} onMouseLeave={()=>setHover(undefined)} onClick={()=>open(item)}>
              <title>{label}</title>
            </path>
          </g>
        })}
      </svg>
      <div className="flow-hub"/>
      {nodes.map(({incoming,key,item,y,width,label,amount,share})=>
        <button type="button" key={key} data-flow={item.tone} className={'flow-label '+(incoming?'origin':'destination')}
          style={{top:y}} aria-label={label} title={label} onClick={()=>open(item)}
          onMouseEnter={()=>setHover(key)} onMouseLeave={()=>setHover(undefined)}
          onFocus={()=>setHover(key)} onBlur={()=>setHover(undefined)}>
          <i style={{height:Math.max(3,width)}}/>
          {item.group && <small>{item.group}</small>}
          <span>{item.name}</span><strong>{unit==='money'?amount:share}</strong>
        </button>)}
    </div>
    <div className="flow-caption">{active?.label ?? 'Select a ribbon or label to see its transactions.'}</div>
    <div className="flow-foot">
      {!!toggles.length && <div className="flow-toggles">{toggles.map(([key,label])=>{
        const pressed=expanded.includes(key)
        return <button type="button" key={key} aria-pressed={pressed} data-flow={key}
          onClick={()=>setExpanded(pressed?expanded.filter(k=>k!==key):[...expanded,key])}>
          <b aria-hidden="true">{pressed?'−':'+'}</b> {label}</button>
      })}</div>}
      <details><summary>How to read this chart</summary>
        <p>Width and percentages show each share of total flow on its side. Refunds reduce purchases in the same category. Any excess appears on the left. Fully offset categories have no ribbon.</p>
        <p>Spending beyond income shows how much net spending exceeded income for the selected dates and filters. Surplus shows how much income was left over. Neither tells you where the difference came from or went. Select either to review all contributing transactions. Transfers and investment activity are excluded.</p>
      </details>
    </div>
  </section>
}
