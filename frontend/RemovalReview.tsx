import { useEffect, useState } from 'react'

type Entry = { id:number, name:string, date:string, account:string, amount_minor:number, currency:string, action:string }
type Item = Entry & {
  version:number, removed:number,
  matches:{ id:number, name:string, date:string, pending:number }[],
  balance:null | { start:string, end:string, without:number, including:number }
}
type Report = { items:Item[], events:(Entry & { recorded_at:string })[] }
type Props = {
  request:<T>(path:string, method?:string, body?:object, signal?:AbortSignal)=>Promise<T>
  money:(amount:number,currency:string)=>string
  revision:unknown
  refresh:()=>void
}
const labels:Record<string,string> = {
  review:'Posted removal · kept for review', legacy:'Earlier removal · first detected',
  possible_duplicate:'Possible replacement · original hidden', restored:'Restored', kept:'Kept',
  dismissed:'Dismissed', returned:'Reappeared in feed', superseded:'Pending hold replaced',
  pending_removed:'Pending hold removed', replay:'Bank repeated removal · decision preserved'
}
const unresolved = (item:Item) => ['review','legacy','possible_duplicate'].includes(item.action)
const path = '/plaid/sandbox/preview/removals'

export function RemovalReview({request,money,revision,refresh}:Props) {
  const [data,setData] = useState<Report>()
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState('')
  const [retry,setRetry] = useState(0)
  const [confirmation,setConfirmation] = useState('')
  useEffect(()=>{
    const controller = new AbortController()
    setConfirmation('')
    request<Report>(path,'GET',undefined,controller.signal).then(setData).catch(e=>{
      if (!controller.signal.aborted) setError(e.message)
    })
    return ()=>controller.abort()
  },[request,revision,retry])

  async function decide(item:Item, action:string) {
    const key = item.version + action
    if ((action==='dismiss' || item.matches.length) && confirmation!==key) {
      setConfirmation(key)
      return
    }
    setError('')
    setBusy(true)
    try {
      await request(path+'/'+item.id,'POST',{version:item.version, action, confirm_duplicate:confirmation===key})
      setRetry(n=>n+1)
      refresh()
    } catch(e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
      setConfirmation('')
    }
  }
  const amount = (item:Entry)=>money(-item.amount_minor,item.currency)
  const pending = data?.items.filter(unresolved) ?? []
  const resolved = data?.items.filter(item=>!unresolved(item)) ?? []
  function row(item:Item) {
    const b = item.balance
    const actions = item.removed ? ['restore'] : unresolved(item) ? ['keep','dismiss'] : ['dismiss']
    if (item.removed && unresolved(item)) actions.push('dismiss')
    const confirming = actions.find(action=>confirmation===item.version+action)
    return <article className="removal-item" key={item.version}>
      <strong>{item.name} · {amount(item)}</strong>
      <small>{item.date} · {item.account}</small>
      <small>{item.removed?'Hidden':'Included'} · {labels[item.action]}</small>
      {!!item.matches.length && <div><strong>Same amount within 7 days</strong>
        {item.matches.map(m=><small key={m.id}>{m.name} · {m.date} · {m.pending?'Pending':'Posted'}</small>)}
      </div>}
      {b ? <details><summary>{b.including < b.without ? 'Smaller balance gap with entries' : 'Check account balances'}</summary>
        <small>{b.start} to {b.end} · Difference between snapshot changes and posted activity for this account</small>
        <small>Without all flagged entries · {money(b.without,item.currency)}</small>
        <small>With all flagged entries · {money(b.including,item.currency)}</small>
        <small>Includes reviewed entries. Posting delays and incomplete history can affect this comparison.</small>
      </details> : <small>Insufficient balance history for comparison</small>}
      {confirming && <small>{confirming==='dismiss'?'Hide this entry from your ledger and reports? You can restore it later.':'Include both entries? Check your statement to avoid counting a purchase twice.'}</small>}
      <div className="inline-actions">
        {actions.filter(a=>!confirming||a===confirming).map(a=><button className="secondary small" key={a} disabled={busy} onClick={()=>void decide(item,a)}>
          {confirming?'Confirm '+a:a==='restore'?'Restore':a==='keep'?'Keep':'Dismiss'}</button>)}
        {confirming && <button className="secondary small" onClick={()=>setConfirmation('')}>Cancel</button>}
      </div>
    </article>
  }
  return <details className="merchant-rules removal-panel" data-review-needed={!!error || pending.length>0}>
    <summary>
      <span>Removed transactions</span>
      <span className="review-counts" role="status">
        {pending.length>0 && <strong>{pending.length} to review</strong>}
        {error ? <strong>Retry</strong> : !data ? 'Checking…' : !pending.length && 'All clear'}
      </span>
    </summary>
    <p>All saved dates. Posted removals stay included unless a likely replacement is found. Check against your statement before dismissing.</p>
    {error && <p role="alert">{error} <button className="secondary small" onClick={()=>{setError('');setRetry(n=>n+1)}}>Refresh</button></p>}
    {pending.map(row)}
    {!!resolved.length && <details><summary>Reviewed · {resolved.length}</summary>{resolved.map(row)}</details>}
    <details><summary>Recent removal history</summary>
      {data?.events.length===0 && <small>No removal events recorded yet.</small>}
      <div className="rules-scroll">{data?.events.map(e=><div className="removal-item" key={e.id}>
        <strong>{labels[e.action]}</strong><small>{new Date(e.recorded_at).toLocaleString()}</small>
        <small>{e.name} · {amount(e)} · {e.date} · {e.account}</small>
      </div>)}</div>
    </details>
  </details>
}
