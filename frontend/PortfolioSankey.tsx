import {useId,useMemo,useState, type CSSProperties} from 'react'
import {ribbon} from './CashSankey'
import {ViewSelector} from './ViewSelector'
import {portfolioFlow,type FlowNode} from './portfolioFlow'
import './portfolioSankey.css'

type Props = {
  accounts:Parameters<typeof portfolioFlow>[0]
  positions:Parameters<typeof portfolioFlow>[1]
  money:(amount:number)=>string
}
const palette=['#478bf5','#17b584','#9975f6','#f09946','#13a9c6','#ee6773','#b69a64']

export function PortfolioSankey({accounts,positions,money}:Props) {
  const [view,setView]=useState<'classes'|'holdings'>('classes')
  const [unit,setUnit]=useState<'money'|'share'>('money')
  const [all,setAll]=useState(false)
  const [selected,select]=useState<FlowNode>()
  const [hover,highlight]=useState<FlowNode>()
  const id=useId()
  const detail=view==='holdings'
  const model=useMemo(()=>portfolioFlow(accounts,positions,detail,all),[accounts,positions,detail,all])
  const {owners,assets,securities,height,total,links}=model
  if(!total) return null
  const colors=new Map(assets.map((asset,i)=>[asset.name,palette[i%palette.length]]))
  const rows=owners.flatMap(n=>n.rows)
  const names=new Map(accounts.map(a=>[a.id,a.name]))
  const current=selected && rows.includes(selected.rows[0])?selected:undefined
  const active=hover??current
  const focus=new Set(active?.rows)
  const share=(value:number)=>value/total<.001?'<0.1%':(value/total*100).toFixed(1)+'%'
  const format=(value:number)=>unit==='money'?money(value):share(value)
  const description=(n:FlowNode)=>n.name+' · '+money(n.amount)+' · '+share(n.amount)
  const toggle=(n:FlowNode)=>select(n===current?undefined:n)
  function label(n:FlowNode,side:string,index:number) {
    const style={top:n.y,'--stream':colors.get(n.asset)??'var(--text)'} as CSSProperties
    return <button key={side+index} type="button" className={'flow-label '+side}
      style={style} title={description(n)} aria-label={description(n)} aria-pressed={current===n}
      onFocus={()=>highlight(n)} onBlur={()=>highlight(undefined)}
      onMouseEnter={()=>highlight(n)} onMouseLeave={()=>highlight(undefined)} onClick={()=>toggle(n)}>
      <i style={{height:Math.max(3,n.width)}}/>
      {detail&&n.asset&&<small>{n.asset}</small>}
      <span>{n.label}</span><strong>{format(n.amount)}</strong>
    </button>
  }
  return <section className="card cash-sankey portfolio-flow" aria-label="Investment allocation Sankey">
    <div className="flow-head">
      <div><h2>How your accounts are invested</h2><small>{money(total)} · Current positive USD holdings, including cash</small></div>
      <div className="flow-controls">
        <ViewSelector label="Allocation detail" value={view} onChange={value=>{setView(value);select(undefined);highlight(undefined)}}
          options={[{value:'classes',label:'Asset classes'},{value:'holdings',label:'Holdings'}]}/>
        <ViewSelector label="Allocation units" value={unit} onChange={setUnit}
          options={[{value:'money',label:'$'},{value:'share',label:'%'}]}/>
      </div>
    </div>
    <div className="flow-titles"><span>Accounts</span>{detail&&<span>Asset classes</span>}<span>{detail?'Holdings':'Asset classes'}</span></div>
    <div className="flow-plot" style={{height}}>
      <svg aria-hidden="true" viewBox={`0 0 1000 ${height}`} preserveAspectRatio="none">
        {links.map((stage,k)=>stage.map(({a,b,rows,amount,start,end,width},i)=>{
          const node={...b,name:a.name+' → '+b.name,rows,amount}
          const key=id+'-'+k+'-'+i
          const muted=active&&!rows.some(p=>focus.has(p))
          return <g key={key} style={{color:colors.get(b.asset)}} className={muted?'dim':''}>
            <defs><linearGradient id={key}><stop stopColor="currentColor" stopOpacity=".34"/><stop offset="1" stopColor="currentColor" stopOpacity=".73"/></linearGradient></defs>
            <path d={ribbon(k*500,start,detail?(k+1)*500:1000,end,width)} fill={`url(#${key})`}
              onMouseEnter={()=>highlight(node)} onMouseLeave={()=>highlight(undefined)}
              onClick={()=>select(node)}><title>{description(node)}</title></path>
          </g>
        }))}
      </svg>
      {owners.map((n,i)=>label(n,'origin',i))}
      {detail&&assets.map((n,i)=><button type="button" key={i} className="allocation-junction"
        style={{top:n.y,height:Math.max(5,n.width),background:colors.get(n.name)}}
        aria-label={description(n)} title={description(n)} onClick={()=>toggle(n)}
        onMouseEnter={()=>highlight(n)} onMouseLeave={()=>highlight(undefined)}
        onFocus={()=>highlight(n)} onBlur={()=>highlight(undefined)}/>)}
      {(detail?securities:assets).map((n,i)=>label(n,'destination',i))}
    </div>
    <div className="flow-caption">{active?description(active):'Select an account or allocation to see its positions.'}</div>
    {current&&<div className="allocation-selection">
      <div className="flow-head"><strong>{description(current)}</strong>
        <button className="secondary small" onClick={()=>select(undefined)}>Clear selection</button></div>
      <ul>{current.rows.map((p,i)=><li key={i}>
        <span>{p.name}<small>{names.get(p.account_id)} · {p.asset}</small></span>
        <strong className="numeric">{money(p.value_minor!)}</strong>
      </li>)}</ul>
    </div>}
    <div className="flow-foot">
      {detail&&(model.more||all)&&<button className="secondary small" onClick={()=>{setAll(!all);select(undefined)}}>{all?'Group smaller holdings':'Show every holding'}</button>}
      <details><summary>How to read this chart</summary>
        <p>Each color represents an asset class. Ribbon widths show the portion of the selected holdings at current market value. Percentages use the full selected allocation. The date range and holdings search do not change it.</p>
        <p>Holdings combines positions with the same security ID within an asset class. Select a holding to see each account’s share. Funds are shown as individual holdings without looking through to their underlying stocks.</p>
      </details>
    </div>
  </section>
}
