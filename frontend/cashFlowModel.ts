type Row = {id:number, kind:string, amount_minor:number, category_id:number|null, category_name:string|null}
export type Stream = {name:string, tone:string, amount:number, ids:number[], group?:string}
export const groups = {needs:'Needs', wants:'Wants', savings:'Savings & extra debt', uncategorized:'Uncategorized'}

function combine(rows:Stream[], name:string, tone:string):Stream {
  return {name, tone, amount:rows.reduce((total,r)=>total+r.amount,0), ids:rows.flatMap(r=>r.ids)}
}

// The report has already filtered accounts, status, dates, transfers and unclassified credits.
export function cashFlowModel(rows:Row[], buckets:Record<number,string>, expanded:string[]) {
  const categories = new Map<string,Stream>()
  for (const tx of rows) {
    const income = tx.kind==='income'
    if (!income && tx.kind!=='expense' && tx.kind!=='refund') continue
    const key = (income?'income':'expense') + tx.category_id
    const tone = income ? 'income' : tx.category_id ? buckets[tx.category_id] ?? 'needs' : 'uncategorized'
    const item:Stream = categories.get(key) ?? {
      name:tx.category_name || (income?'Other income':'Uncategorized'), tone, amount:0, ids:[]
    }
    item.amount += tx.amount_minor * (tx.kind==='refund'?-1:1)
    item.ids.push(tx.id)
    categories.set(key,item)
  }
  const streams = [...categories.values()].sort((a,b)=>b.amount-a.amount || a.name.localeCompare(b.name))
  const income = streams.filter(s=>s.tone==='income' && s.amount>0)
  const sources = expanded.includes('income') ? [...income] : income.length ? [combine(income,'Income','income')] : []
  const refunds = streams.filter(s=>s.amount<0)
  if (refunds.length) {
    const credit = combine(refunds,'Excess refunds','refund')
    sources.push({...credit,amount:-credit.amount})
  }
  const destinations:Stream[] = []
  const toggles = income.length ? [['income','Income']] : []
  for (const [tone,label] of Object.entries(groups)) {
    const items = streams.filter(s=>s.tone===tone && s.amount>0)
    if (!items.length) continue
    if (tone!=='uncategorized') toggles.push([tone,label])
    if (expanded.includes(tone) && tone!=='uncategorized') {
      destinations.push(...items.map(s=>({...s,group:label})))
    } else destinations.push(combine(items,label,tone))
  }
  const incoming = sources.reduce((sum,s)=>sum+s.amount,0)
  const outgoing = destinations.reduce((sum,s)=>sum+s.amount,0)
  const net = incoming-outgoing
  const ids = rows.map(row=>row.id)
  if (net>0) destinations.push({name:'Surplus',tone:'surplus',amount:net,ids})
  if (net<0) sources.push({name:'Spending beyond income',tone:'shortfall',amount:-net,ids})
  return {sources,destinations,total:Math.max(incoming,outgoing),net,toggles}
}
