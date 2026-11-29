import {useEffect,useState} from 'react'
import type {DateBounds} from './reportDates'

type Request=<T>(path:string,method?:string,body?:object,signal?:AbortSignal)=>Promise<T>
type Money=(value:number,currency?:string)=>string
type Row={id:string;date:string;name:string;type:string|null;subtype:string|null;quantity:number|string|null;price:number|string|null;fees_minor:number|null;amount_minor:number|null;currency:string|null}
type Result={rows:Row[];total:number;page_size:number}
const title=(value:string|null)=>value?value.replaceAll('_',' ').replace(/\b\w/g,letter=>letter.toUpperCase()):'Activity'
const units=(value:number|string|null)=>value===null||!String(value).trim()||!Number.isFinite(Number(value))?'Not supplied':new Intl.NumberFormat('en-US',{maximumFractionDigits:8}).format(Number(value))

export function HoldingHistory({path,account,security,name,request,money,bounds,revision,openBank}:{path:string;account:string;security:string;name:string;request:Request;money:Money;bounds?:DateBounds;revision:number;openBank:()=>void}) {
  const [open,setOpen]=useState(false)
  const [allDates,setAllDates]=useState(false)
  const [page,setPage]=useState(1)
  const [attempt,setAttempt]=useState(0)
  const [result,setResult]=useState<{key:string;data:Result}>()
  const [error,setError]=useState('')
  const start=allDates?'':bounds?.start??''
  const end=allDates?'':bounds?.end??''
  const key=JSON.stringify([path,account,security,start,end,page,revision,attempt])
  useEffect(()=>{setPage(1)},[path,account,security,start,end])
  useEffect(()=>{
    if(!open)return
    const controller=new AbortController()
    setError('')
    const params=new URLSearchParams({account,security,page:String(page)})
    if(start)params.set('start',start)
    if(end)params.set('end',end)
    request<Result>(path+'/activity?'+params,'GET',undefined,controller.signal)
      .then(data=>{if(!controller.signal.aborted)setResult({key,data})})
      .catch(failure=>{if(!controller.signal.aborted)setError(failure.message)})
    return ()=>controller.abort()
  },[open,key,request])
  const data=result?.key===key?result.data:undefined
  const format=(value:number|null,currency:string|null)=>value===null||!currency?'Not supplied':money(value,currency)
  function price(row:Row) {
    if(row.price===null||!String(row.price).trim()||!Number.isFinite(Number(row.price))||!row.currency)return 'Not supplied'
    try{return new Intl.NumberFormat('en-US',{style:'currency',currency:row.currency,maximumFractionDigits:8}).format(Number(row.price))}catch{return units(row.price)+' '+row.currency}
  }
  return <details className="holding-history" onToggle={event=>{if(event.target===event.currentTarget)setOpen(event.currentTarget.open)}}>
    <summary>Transaction history</summary>
    {open&&<div className="holding-history-body">
      <label className="checkbox"><input type="checkbox" aria-label={'All saved history for '+name} checked={allDates} onChange={event=>{setAllDates(event.target.checked);setPage(1)}}/>All saved dates for this holding</label>
      <p className="analytics-note">{allDates?'All saved dates':start||end?'Reporting period: '+(start||'earliest saved')+' through '+(end||'latest saved'):'All saved dates'} · This security in this account only. Saved broker activity may be incomplete; opening this history does not sync your bank.</p>
      {error?<p className="analytics-note" role="alert">Could not load this holding’s history. <button className="secondary small" onClick={()=>setAttempt(value=>value+1)}>Retry history</button></p>:!data?<p className="analytics-note" role="status">Loading transaction history…</p>:<>
        <small>{data.total} {data.total===1?'transaction':'transactions'} · Newest first</small>
        {!data.rows.length&&<div className="holding-history-empty"><p>No saved activity matches these dates. This does not mean the holding has never been traded.</p>{!allDates&&<button className="secondary small" onClick={()=>{setAllDates(true);setPage(1)}}>Search all saved dates</button>}<button className="secondary small" onClick={openBank}>View activity sync status</button></div>}
        <div className="holding-history-rows">{data.rows.map(row=><details className="holding-history-row" key={row.id}>
          <summary><span><strong>{title(row.subtype??row.type)}</strong><time dateTime={row.date}>{row.date}</time></span><span className="holding-history-amount"><strong className="numeric">{format(row.amount_minor===null?null:Math.abs(row.amount_minor),row.currency)}</strong><small>{row.amount_minor===null?'Direction unavailable':row.amount_minor>0?'Cash out':row.amount_minor<0?'Cash in':'No cash movement'}</small></span></summary>
          <p className="analytics-note">{row.name}</p><dl className="investment-facts"><div><dt>Quantity</dt><dd className="numeric">{units(row.quantity)}</dd></div><div><dt>Execution price</dt><dd className="numeric">{price(row)}</dd></div><div><dt>Fees</dt><dd className="numeric">{format(row.fees_minor,row.currency)}</dd></div></dl>
        </details>)}</div>
        {data.total>data.page_size&&<div className="pagination"><button className="secondary small" aria-label={'Previous history for '+name} disabled={page===1} onClick={()=>setPage(value=>value-1)}>Previous</button><small>Page {page} of {Math.ceil(data.total/data.page_size)}</small><button className="secondary small" aria-label={'Next history for '+name} disabled={page*data.page_size>=data.total} onClick={()=>setPage(value=>value+1)}>Next</button></div>}
      </>}
    </div>}
  </details>
}
