import {useEffect,useState} from 'react'

type Request=<T>(path:string,method?:string,body?:object,signal?:AbortSignal)=>Promise<T>
type Money=(value:number,currency?:string)=>string
type Bucket={amount_minor:number;count:number;missing:number}
type Row={id:string;account_name:string;date:string;name:string;category:string;subtype:string|null;currency:string|null;amount_minor:number|null;security_name:string|null;ticker:string|null;quantity:number|string|null;price:number|string|null;fees_minor:number|null;provider:object;security:object}
type Result={totals:Record<string,Record<string,Bucket>>;excluded_currency:number;rows:Row[];total:number;page_size:number;state:{activity_at:string|null;activity_start:string|null;activity_end:string|null}|null}
const labels:Record<string,string>={deposit:'Money added',withdrawal:'Money withdrawn',dividend:'Cash dividends',interest:'Cash interest',buy:'Purchases',sell:'Sales',reinvestment:'Reinvestments',fee:'Fees & taxes',transfer:'Unclear transfers',internal:'Between investment accounts',other:'Other activity'}
const units=(value:number|string|null)=>value===null?'Not supplied':String(value)

export function InvestmentCashFlow({path,account,start,end,revision,request,money,openBank}:{path:string;account:string;start:string;end:string;revision:number;request:Request;money:Money;openBank:()=>void}) {
  const [category,setCategory]=useState('')
  const [currency,setCurrency]=useState('')
  const [search,setSearch]=useState('')
  const [page,setPage]=useState(1)
  const [attempt,setAttempt]=useState(0)
  const [result,setResult]=useState<{key:string;scope:string;data:Result}>()
  const [error,setError]=useState('')
  const key=JSON.stringify([path,account,start,end,revision,category,currency,search,page,attempt])
  const scope=JSON.stringify([path,account,start,end,revision])
  const summary=result?.scope===scope?result.data:undefined
  const data=result?.key===key?result.data:undefined
  useEffect(()=>{setPage(1)},[account,start,end,category,currency,search,revision])
  useEffect(()=>{
    const controller=new AbortController()
    const params=new URLSearchParams({page:String(page),search})
    for(const [name,value] of Object.entries({account,start,end,category,currency}))if(value)params.set(name,value)
    setError('')
    request<Result>(path+'/cash-flow?'+params,'GET',undefined,controller.signal)
      .then(data=>{if(!controller.signal.aborted)setResult({key,scope,data})})
      .catch(failure=>{if(!controller.signal.aborted)setError(failure.message)})
    return()=>controller.abort()
  },[key,request])
  const currencies=result?Object.keys(result.data.totals).sort():[]
  const selected=currency||(currencies.includes('USD')?'USD':currencies[0])
  const totals=summary?.totals[selected]
  const format=(amount:number|null,code:string|null)=>amount===null||!code?'Not supplied':money(amount===0?0:amount,code)
  function price(row:Row) {
    if(row.price===null||!row.currency||!Number.isFinite(Number(row.price)))return 'Not supplied'
    try{return new Intl.NumberFormat('en-US',{style:'currency',currency:row.currency,maximumFractionDigits:8}).format(Number(row.price))}
    catch{return units(row.price)+' '+row.currency}
  }
  function totalFor(group:string) {
    const item=totals?.[group]
    return !item?'—':item.missing?'Incomplete':format((group==='withdrawal'?-1:1)*item.amount_minor,selected)
  }
  return <section className="investment-cash-flow" aria-label="Investment cash flow">
    <div className="investment-cash-heading"><div><h2>Cash flow</h2><p className="analytics-note">{start||'First saved date'} through {end||'Latest saved date'} · Selected investment accounts</p></div><label>Currency<select aria-label="Cash flow currency" value={currency} onChange={event=>setCurrency(event.target.value)}><option value="">All · summary {selected??'—'}</option>{currencies.map(code=><option key={code} value={code}>{code}</option>)}</select></label></div>
    <p className="analytics-note">Money added includes identifiable cash transfers from your own accounts. It is funding, not new income. Dividends and interest are shown separately.</p>

      <div className="investment-cash-kpis">{['deposit','withdrawal','dividend','interest'].map(group=><button key={group} className={'investment-cash-kpi'+(category===group?' selected':'')} aria-pressed={category===group} onClick={()=>{setCategory(current=>current===group?'':group);setCurrency(selected??'')}}><span>{labels[group]}</span><strong className="numeric">{totalFor(group)}</strong><small>{totals?.[group]?.count??0} {totals?.[group]?.count===1?'record':'records'} · {selected??'No currency reported'}{totals?.[group]?.missing?' · amounts missing':''}</small></button>)}</div>
      {summary&&<details className="investment-cash-guide"><summary>How cash flow differs from returns</summary><p>Money added and withdrawn use cash deposits, withdrawals and identifiable cash transfers. Clearly matched movements between selected investment accounts are listed separately and excluded from funding totals. A single-account view includes cash moving to or from that account. Transfers without cash evidence stay in Unclear transfers; unmatched internal movements may still appear as funding. Cash dividends and interest use the broker’s explicit cash labels. Reinvestment purchases are shown separately and are not counted again as cash income. A reversed cash payment reduces its category total. Purchases, sales and transfers do not establish new income or investment returns. This view does not change spending reports, account balances or Ready to assign.</p><p>Summary cards cover all saved records for the selected accounts and period, independent of the list filters below. Currencies are never added together. Zero means no net reported amount in this saved scope, not guaranteed complete history. Trading amounts can already include fees; fee fields are not added again.</p><p>Activity last retrieved: {summary.state?.activity_at?new Date(summary.state.activity_at).toLocaleString():'Not synced'}. Saved sync coverage: {summary.state?.activity_start??'Not supplied'} through {summary.state?.activity_end??'Not supplied'}. Coverage does not guarantee the broker supplied every event.</p>{summary.excluded_currency>0&&<p>{summary.excluded_currency} records without an official currency are excluded from currency totals.</p>}<button className="secondary small" onClick={openBank}>View sync status</button></details>}
      <div className="investment-cash-filters"><input type="search" aria-label="Search cash flow" placeholder="Find activity, security or account" value={search} maxLength={120} onChange={event=>setSearch(event.target.value)}/><select aria-label="Cash flow category" value={category} onChange={event=>setCategory(event.target.value)}><option value="">All activity</option>{Object.entries(labels).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select><button className="secondary small" onClick={()=>{setCategory('');setCurrency('');setSearch('')}}>Reset filters</button></div>
      {error?<p className="notice" role="alert">{error}<button className="secondary small" onClick={()=>setAttempt(value=>value+1)}>Retry</button></p>:!data?<p role="status">Loading cash flow…</p>:<>
      <p className="analytics-note">{data.total} matching records · {currency?currency:'All currencies in list'} · Newest first</p>
      {!data.total&&<p className="empty">No saved activity matches this view. Try another period or check activity sync coverage.</p>}
      {data.rows.map(row=><details className="investment-row investment-cash-row" key={row.id}><summary><div><strong>{row.name}</strong><small>{row.date} · {row.account_name}</small><span className="chip">{labels[row.category]}</span></div><div className="investment-row-value"><strong className={'numeric '+(!['transfer','internal'].includes(row.category)&&row.amount_minor!==null&&row.amount_minor<0?'positive':'')}>{format(row.amount_minor===null?null:Math.abs(row.amount_minor),row.currency)}</strong><small>{row.category==='internal'?'Between selected accounts':row.category==='transfer'?'Reported transfer value':row.amount_minor===null?'Direction unavailable':row.amount_minor<0?'Cash in':row.amount_minor>0?'Cash out':'No reported cash movement'}</small></div></summary><div className="investment-expanded"><dl className="investment-facts"><div><dt>Security</dt><dd>{row.security_name??'Not supplied'} {row.ticker}</dd></div><div><dt>Broker subtype</dt><dd>{row.subtype??'Not supplied'}</dd></div><div><dt>Quantity</dt><dd>{units(row.quantity)}</dd></div><div><dt>Execution price</dt><dd>{price(row)}</dd></div><div><dt>Reported fees</dt><dd>{format(row.fees_minor,row.currency)}</dd></div></dl>{row.category==='internal'&&<p className="analytics-note">Matched to an opposite cash movement with an explicit account reference. Excluded from money added and withdrawn across these selected accounts.</p>}{row.category==='transfer'&&<p className="analytics-note">A broker-reported transfer may move cash or securities. Its amount alone does not identify payroll, a contribution or a withdrawal.</p>}<details className="investment-provider"><summary>Provider details</summary><pre>{JSON.stringify({record:row.provider,security:row.security},null,2)}</pre></details></div></details>)}
      {data.total>data.page_size&&<div className="pagination"><button className="secondary small" disabled={page===1} onClick={()=>setPage(value=>value-1)}>Previous</button><small>Page {page} of {Math.ceil(data.total/data.page_size)}</small><button className="secondary small" disabled={page*data.page_size>=data.total} onClick={()=>setPage(value=>value+1)}>Next</button></div>}
    </>}
  </section>
}
