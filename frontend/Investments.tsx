import { useEffect, useState } from 'react'
import { Chart } from './Charts'
import type {DateBounds} from './reportDates'
import { recordedHistory } from './recordedHistory'
import { SnapshotGuide } from './BankingHistory'
import { ViewSelector } from './ViewSelector'
import {InvestmentCashFlow} from './InvestmentCashFlow'
import {PortfolioSankey} from './PortfolioSankey'
import {HoldingHistory} from './HoldingHistory'
import {orderInvestmentAccounts,moveInvestmentAccount} from './investmentAccountOrder'
import {positionMetrics,positiveUsdHoldings,positiveUsdPosition} from './positionMetrics'

type Request = <T>(path: string, method?: string, body?: object, signal?: AbortSignal) => Promise<T>
type Money = (value: number, currency?: string) => string
type Account = { id: string; name: string; subtype: string | null; currency: string | null; current_minor: number | null; checked_at: string | null }
type Holding = { account_id: string; security_id: string; name: string; ticker: string | null; type: string | null; cash_equivalent: boolean; currency: string | null;
  quantity: number | string | null; price: number | string | null; value_minor: number | null; cost_basis_minor: number | null; gain_minor: number | null;
  price_as_of: string | null; retrieved_at: string; provider: object; security: object }
type Portfolio = { accounts: Account[]; holdings: Holding[]; state: { holdings_at: string | null; activity_at: string | null; activity_start: string | null; activity_end: string | null } | null;
  history: { date: string; accounts: { account_id: string; currency: string | null; value_minor: number | null; saved_balance_minor?:number|null }[] }[] }
type Activity = { id: string; account_name: string; date: string; name: string; type: string | null; subtype: string | null; quantity: number | string | null;
  security_name: string | null; ticker: string | null; amount_minor: number | null; price: number | string | null; fees_minor: number | null; currency: string | null; provider: object; security: object }
type ActivityPage = { rows: Activity[]; total: number; page_size: number }
const sandboxPath = '/plaid/sandbox/investments'
const stamp = (value: string | null | undefined) => value ? new Date(value).toLocaleString() : 'Not synced'
const quantity = (value: number | string | null) => value != null && Number.isFinite(Number(value)) ? new Intl.NumberFormat('en-US', { maximumFractionDigits: 8 }).format(Number(value)) : '—'
const nameOf = (kind: string | null) => kind === 'etf' ? 'ETF' : kind ? kind.replaceAll('_', ' ').replace(/\b\w/g, letter => letter.toUpperCase()) : 'Other'

function ProviderDetails({ provider, security }: { provider: object; security: object }) {
  return <details className="investment-provider"><summary>Provider details</summary><pre>{JSON.stringify({ record: provider, security }, null, 2)}</pre></details>
}

export function Investments({ sandbox, managed, live, request, money, openBank, onChanged, openTestScenario, periodBounds, demo=false, preferenceKey = live ? 'live' : 'sandbox' }: {
  sandbox: boolean; managed?: boolean; live?: boolean; request: Request; money: Money; openBank: () => void; onChanged: () => void; openTestScenario?: () => void; periodBounds?: DateBounds; demo?:boolean; preferenceKey?:string
}) {
  const path = live ? '/plaid/live/investments' : sandboxPath
  const orderPath='/investment-order/'+encodeURIComponent(preferenceKey)
  const [accountOrder,setAccountOrder]=useState<string[]>([])
  const [orderReady,setOrderReady]=useState(false)
  const [orderBusy,setOrderBusy]=useState(false)
  const [orderMessage,setOrderMessage]=useState('')
  const [orderAttempt,setOrderAttempt]=useState(0)
  useEffect(()=>{
    const controller=new AbortController()
    setOrderReady(false)
    request<{account_ids:string[]}>(orderPath,'GET',undefined,controller.signal)
      .then(result=>{if(!controller.signal.aborted){setAccountOrder(result.account_ids);setOrderReady(true);setOrderMessage('')}})
      .catch(()=>{if(!controller.signal.aborted)setOrderMessage('Could not load saved account order. Retry before rearranging.')})
    return()=>controller.abort()
  },[request,orderPath,orderAttempt])
  async function saveOrder(next:string[]) {
    if(!orderReady||orderBusy)return
    setOrderBusy(true)
    try {
      const saved=await request<{account_ids:string[]}>(orderPath,'PUT',{account_ids:next})
      setAccountOrder(saved.account_ids)
      setOrderMessage('Account order saved on this computer.')
    }catch{setOrderMessage('Could not save account order. Try again. Your saved order was kept.')}
    finally{setOrderBusy(false)}
  }
  const [data, setData] = useState<Portfolio>()
  const [activity, setActivity] = useState<ActivityPage>()
  const [tab, setTab] = useState('holdings')
  const [account, setAccount] = useState('')
  const [search, setSearch] = useState('')
  const [kind, setKind] = useState('')
  const [start, setStart] = useState('')
  const [end, setEnd] = useState('')
  const activityStart=periodBounds?periodBounds.start??'':start
  const activityEnd=periodBounds?periodBounds.end??'':end
  const [page, setPage] = useState(1)
  const [holdingPages,setHoldingPages] = useState<Record<string,number>>({})
  const [revision, setRevision] = useState(0)
  const [busy, setBusy] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [activityError, setActivityError] = useState('')
  const [message, setMessage] = useState('')

  useEffect(() => {
    if (!sandbox) return
    const controller = new AbortController()
    request<Portfolio>(path, 'GET', undefined, controller.signal).then(setData)
      .catch(failure => { if (!controller.signal.aborted) setError(failure.message) })
    return () => controller.abort()
  }, [sandbox, live, request, revision])

  useEffect(() => { setPage(1); setHoldingPages({}) }, [account, search, kind, activityStart, activityEnd, revision])
  useEffect(() => {
    if (!sandbox || tab !== 'activity') return
    const controller = new AbortController()
    const params = new URLSearchParams({ search, page: String(page) })
    if (account) params.set('account', account)
    if (kind) params.set('kind', kind)
    if (activityStart) params.set('start', activityStart)
    if (activityEnd) params.set('end', activityEnd)
    setLoading(true); setActivity(undefined); setActivityError('')
    request<ActivityPage>(path + '/activity?' + params, 'GET', undefined, controller.signal).then(setActivity)
      .catch(failure => { if (!controller.signal.aborted) setActivityError(failure.message) })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [sandbox, live, request, tab, account, search, kind, activityStart, activityEnd, page, revision])

  async function sync(activityOnly: boolean, full = false) {
    setBusy(true); setError(''); setMessage('')
    try {
      const result = await request<{ count: number }>(path + '/sync' + (activityOnly ? '?activity=true' + (full ? '&full=true' : '') : ''), 'POST')
      setMessage(`${activityOnly ? 'Activity' : 'Holdings'} synced · ${result.count} records retrieved.`)
      setRevision(value => value + 1); onChanged()
    } catch (failure) { setError((failure as Error).message) }
    finally { setBusy(false) }
  }

  if (!sandbox) return <section className="card"><h2>Investment sync starts in Sandbox</h2><p className="muted">Choose Sandbox preview in the workspace selector to view and test holdings and investment activity. Your manual accounts remain on Accounts.</p></section>
  if (!data) return <section className="card">{error ? <p className="notice" role="alert">{error}<button className="secondary small" onClick={() => { setError(''); setRevision(value => value + 1) }}>Retry</button></p> : <p role="status">Loading investments…</p>}</section>
  const orderedAccounts=orderInvestmentAccounts(data.accounts,accountOrder)
  const accounts = orderedAccounts.filter(item => !account || item.id === account)
  const usd = accounts.filter(item => item.currency === 'USD')
  const complete = usd.length > 0 && usd.every(item => item.current_minor !== null)
  const total = complete ? usd.reduce((sum, item) => sum + item.current_minor!, 0) : null
  const allHoldings = data.holdings.filter(item => accounts.some(a => a.id === item.account_id))
  const holdings = allHoldings.filter(item => !search || `${item.name} ${item.ticker ?? ''}`.toLowerCase().includes(search.toLowerCase()))
    .sort((a, b) => (b.value_minor ?? -Infinity) - (a.value_minor ?? -Infinity))
  const exposure = new Map<string, number>()
  const positions=allHoldings.filter(positiveUsdPosition).map(item=>({
    ...item,asset:item.cash_equivalent ? 'Cash & equivalents' : nameOf(item.type)
  }))
  positions.forEach(item => {
    exposure.set(item.asset, (exposure.get(item.asset) ?? 0) + item.value_minor!)
  })
  const allocation = [...exposure.entries()].sort((a, b) => b[1] - a[1])
  const allocationTotal = positiveUsdHoldings(allHoldings)
  const history = recordedHistory(data.history.map(point => ({...point, accounts:point.accounts.map(observed=>({...observed,value_minor:observed.currency==='USD'?observed.value_minor:null}))})), usd.map(item=>item.id))
  const format = (value: number | null, currency: string | null) => value === null || !currency ? 'Not supplied' : money(value, currency)
  const signedGain = (value:number,currency:string|null) => (value>0?'+':'')+format(value,currency)
  const percent = (value:number) => new Intl.NumberFormat('en-US',{minimumFractionDigits:2,maximumFractionDigits:2}).format(value)+'%'
  const weightScope = account ? accounts[0]?.name ?? 'Selected account' : 'All investment accounts'
  function price(value: number | string | null, currency: string | null) {
    if (value == null || !currency || !Number.isFinite(Number(value))) return '—'
    try { return new Intl.NumberFormat('en-US', { style: 'currency', currency, maximumFractionDigits: 8 }).format(Number(value)) }
    catch { return quantity(value) + ' ' + currency }
  }

  function holdingRow(item:Holding) {
            const metrics=positionMetrics(item,allocationTotal)
            const shares=['equity','etf','mutual fund','mutual_fund'].includes(item.type??'')
            const unitLabel=shares?'Shares':'Units'
            return <details className="investment-row" key={item.account_id + ':' + item.security_id}>
            <summary><div className="holding-identity"><span className="holding-symbol" aria-hidden="true">{(item.ticker??nameOf(item.type)).slice(0,4)}</span><span className="holding-title"><strong>{item.name}</strong><small>{item.ticker ?? nameOf(item.type)}{item.ticker?' · '+nameOf(item.type):''}</small></span></div><div className="investment-row-value"><strong className="numeric">{format(item.value_minor, item.currency)}</strong><small>{quantity(item.quantity)} {unitLabel.toLowerCase()}</small>{metrics.gain!==null&&<small className={'position-return '+(metrics.gain<0?'negative':metrics.gain>0?'positive':'')} aria-label="Unrealized gain or loss">Unrealized {signedGain(metrics.gain,item.currency)}{metrics.gainPercent!==null?' ('+(metrics.gainPercent>0?'+':'')+percent(metrics.gainPercent)+')':''}</small>}</div></summary>
            <div className="investment-expanded"><dl className="investment-facts">
              <div><dt>{unitLabel}</dt><dd className="numeric">{quantity(item.quantity)}</dd></div>
              <div><dt>Market value</dt><dd className="numeric">{format(item.value_minor,item.currency)}</dd></div>
              <div><dt>Reported price</dt><dd>{price(item.price, item.currency)}</dd></div>
              <div><dt>Price as of</dt><dd>{item.price_as_of ?? 'Not supplied'}</dd></div>
              <div><dt>Cost basis</dt><dd className="numeric">{format(item.cost_basis_minor, item.currency)}</dd></div>
              <div><dt>Average cost / {shares?'share':'unit'}</dt><dd className="numeric">{item.cash_equivalent?'Not applicable':metrics.averageCost===null?'Not supplied':price(metrics.averageCost,item.currency)}</dd></div>
              <div><dt>Unrealized gain / loss</dt><dd className={'numeric '+(metrics.gain!==null&&metrics.gain<0?'negative':metrics.gain!==null&&metrics.gain>0?'positive':'')}>{item.cash_equivalent?'Not applicable':metrics.gain===null?'Not supplied':signedGain(metrics.gain,item.currency)}{metrics.gainPercent!==null&&<span className="position-return-percent">{(metrics.gainPercent>0?'+':'')+percent(metrics.gainPercent)}</span>}</dd></div>
              <div><dt>Weight in selected USD holdings</dt><dd className="numeric">{metrics.weightPercent===null?'Not available':percent(metrics.weightPercent)}</dd></div>
            </dl>
              <details className="position-metric-help"><summary>How these numbers work</summary><p className="analytics-note">Average cost is reported total cost basis divided by {unitLabel.toLowerCase()}; it may differ from your original purchase price. Unrealized gain/loss compares this position’s value with its basis, excluding sold positions, separate dividends and fees. It is not lifetime total return. Derived cost and return metrics require a positive position quantity; return percentages require positive basis. Weights use the selected accounts before search and pagination, excluding other currencies, missing values and short positions. Current positions are independent of the reporting period.</p></details>
              {!item.cash_equivalent&&metrics.gain===null&&<p className="analytics-note position-missing-basis">{item.cost_basis_minor===null?'Your broker has not supplied cost basis for this position, so average cost and unrealized return cannot be calculated. This applies to crypto and stocks alike.':'Unrealized return is unavailable for this position’s quantity or reported values.'}</p>}
              <small>Retrieved {stamp(item.retrieved_at)} · {item.currency ?? 'Currency not supplied'}. Missing fields are unavailable, not zero.</small><HoldingHistory path={path} account={item.account_id} security={item.security_id} name={item.name} request={request} money={money} bounds={periodBounds} revision={revision} openBank={openBank}/><ProviderDetails provider={item.provider} security={item.security} /></div>
          </details>
  }

  return <div className="investments-page">
    {openTestScenario && <div className="notice"><p>The prepared holdings demo is in the Investments test scenario. Your banking connection stays saved separately.</p><button className="secondary small" onClick={openTestScenario}>Switch to investment demo</button></div>}
    <div className="filters investment-filters"><label>Investment account<select aria-label="Investment account" value={account} onChange={event => setAccount(event.target.value)}><option value="">All investment accounts</option>{orderedAccounts.map(item => <option key={item.id} value={item.id}>{item.name} · {nameOf(item.subtype)}</option>)}</select></label></div>
    <div className="portfolio-layout">
    {!data.state?.holdings_at ? <section className="card investment-empty"><h2>Load your existing portfolio</h2><p className="empty">In Bank sync, choose Sync holdings first, then Sync activity for each investment institution. Existing positions load as holdings, without becoming new income or spending.</p></section> : <>
      <div className="investment-overview">
        <section className="card investment-value"><h2>Portfolio value</h2><small>Current value · header period filters history and activity</small><strong className="hero-value numeric">{total === null ? '—' : money(total)}</strong><p className="muted">Saved USD account balances · cash and securities counted once</p>
          {accounts.some(item => item.currency !== 'USD' || item.current_minor === null) && <p className="notice">Other currencies and missing USD balances are excluded from this total.</p>}
          <Chart periodBounds={periodBounds} history={history} money={money} label="Recorded portfolio value" />
          <details className="metric-note"><summary>How portfolio history is measured</summary><p>History uses saved balances, including deposits and withdrawals. Measuring investment returns requires historical positions and prices.</p></details>
          <SnapshotGuide open={openBank} />
        </section>
        <section className="card investment-allocation"><h2>Where it’s invested</h2><p className="muted">Positive USD holdings · cash included</p>
          {allocation.map(([name, value], index) => <div className="allocation-row" key={name}><div><span>{name}</span><strong className="numeric">{money(value)}</strong></div><div className="allocation-track"><span style={{ width: `${value / allocationTotal * 100}%`, background: `var(${index % 2 ? '--accent' : '--blue'})` }} /></div><small>{(value / allocationTotal * 100).toFixed(1)}%</small></div>)}
          {!allocation.length && <p className="empty">No valued USD holdings reported.</p>}<small>Missing values, other currencies, and short positions are excluded. Holdings may differ from balances because of settlement or update timing.</small>
        </section>
      </div>
      <div className="portfolio-reports">
      <PortfolioSankey key={account} accounts={accounts} positions={positions} money={money}/>
      <section className="card investment-records" data-view={tab}>
        <div className="investment-toolbar">
        <div className="section-heading"><ViewSelector label="Investment view" value={tab} onChange={setTab}
          options={[{ value: 'holdings', label: 'Holdings' }, { value: 'activity', label: 'Activity' }, {value:'cash-flow',label:'Cash flow'}]} />
          {tab!=='cash-flow'&&<small>{tab === 'holdings' ? `${holdings.length} ${holdings.length===1?'position':'positions'}` : `${activity?.total ?? '…'} records`}</small>}</div>
        {tab!=='cash-flow'&&<div className="filters"><input type="search" aria-label="Search investments" placeholder="Find a security or activity" maxLength={120} value={search} onChange={event => setSearch(event.target.value)} />
          {tab === 'activity' && <><select aria-label="Investment activity type" value={kind} onChange={event => setKind(event.target.value)}><option value="">All activity types</option>{['buy', 'sell', 'cash', 'fee', 'transfer', 'cancel'].map(value => <option key={value} value={value}>{nameOf(value)}</option>)}</select>
            {!periodBounds&&<><label>From<input type="date" aria-label="Investment activity from" value={start} onChange={event => setStart(event.target.value)} /></label><label>Through<input type="date" aria-label="Investment activity through" value={end} onChange={event => setEnd(event.target.value)} /></label></>}</>}
        </div>}
          {tab==='holdings'&&<>
          <details className="investment-order"><summary>Arrange accounts</summary>
            <p className="analytics-note">Move accounts up or down. Saved with this workspace on this computer, across browser sessions and app relaunches.</p>
            <ol>{orderedAccounts.map((owner,index)=><li key={owner.id}><span>{owner.name}</span><div><button className="secondary small" aria-label={'Move '+owner.name+' up'} disabled={!orderReady||orderBusy||index===0} onClick={()=>saveOrder(moveInvestmentAccount(orderedAccounts.map(item=>item.id),owner.id,-1))}>↑ Up</button><button className="secondary small" aria-label={'Move '+owner.name+' down'} disabled={!orderReady||orderBusy||index===orderedAccounts.length-1} onClick={()=>saveOrder(moveInvestmentAccount(orderedAccounts.map(item=>item.id),owner.id,1))}>↓ Down</button></div></li>)}</ol>
            <button className="secondary small" disabled={!orderReady||orderBusy} onClick={()=>void saveOrder([])}>Reset account order</button>{!orderReady&&<button className="secondary small" onClick={()=>setOrderAttempt(value=>value+1)}>Retry saved order</button>}<p className="analytics-note" role="status">{orderMessage}</p>
          </details>
          </>}
        </div>
        {tab==='cash-flow'?<>
          {!periodBounds&&<div className="filters"><label>From<input type="date" value={start} onChange={event=>setStart(event.target.value)}/></label><label>Through<input type="date" value={end} onChange={event=>setEnd(event.target.value)}/></label></div>}
          <InvestmentCashFlow path={path} account={account} start={activityStart} end={activityEnd} revision={revision} request={request} money={money} openBank={openBank}/>
        </>:tab === 'holdings' ? <>
          <p className="analytics-note investment-position-scope">Scope: {weightScope}. Weights include positive USD holdings and cash.</p>
          <div className="investment-account-groups">{accounts.map(owner=>{
            const rows=holdings.filter(item=>item.account_id===owner.id)
            const allCount=allHoldings.filter(item=>item.account_id===owner.id).length
            if(search&&!rows.length)return null
            const page=Math.min(holdingPages[owner.id]??1,Math.max(1,Math.ceil(rows.length/12)))
            return <details className="investment-account-group" key={owner.id} open>
              <summary className="investment-account-heading"><div><span className="investment-account-eyebrow">Investment account</span><h3>{owner.name}</h3><small>{nameOf(owner.subtype)} · {rows.length}{search?' of '+allCount:''} {(search?allCount:rows.length)===1?'position':'positions'}</small></div><div className="investment-account-balance"><small>Current saved balance</small><strong className="numeric">{format(owner.current_minor,owner.currency)}</strong>{owner.currency&&<small>{owner.currency}</small>}</div></summary>
              <div className="investment-account-positions"><p className="investment-holdings-label">Holdings in this account</p><div className="investment-holdings">{rows.slice((page-1)*12,page*12).map(holdingRow)}</div>
                {!rows.length&&<p className="empty">No holdings reported for this account.</p>}
                {rows.length>12&&<div className="pagination"><button className="secondary small" aria-label={'Previous holdings for '+owner.name} disabled={page===1} onClick={()=>setHoldingPages(current=>({...current,[owner.id]:page-1}))}>Previous</button><small>Page {page} of {Math.ceil(rows.length/12)}</small><button className="secondary small" aria-label={'Next holdings for '+owner.name} disabled={page*12>=rows.length} onClick={()=>setHoldingPages(current=>({...current,[owner.id]:page+1}))}>Next</button></div>}
              </div>
            </details>
          })}</div>
          {!holdings.length&&!!search&&<p className="empty">No holdings match this view.</p>}
        </> : <>
          <p className="muted">Investment activity is separate from everyday spending. Positive amounts use cash; negative amounts add cash. Shares and cash changes are reported by the broker.</p>
          {loading && <p role="status">Loading activity…</p>}{activityError && <p className="notice" role="alert">{activityError}<button className="secondary small" onClick={() => setRevision(value => value + 1)}>Retry</button></p>}
          {activity?.rows.map(item => <details className="investment-row" key={item.id}><summary><div><strong>{item.name}</strong><small>{item.date} · {item.account_name} · {nameOf(item.subtype ?? item.type)}</small></div><strong className="numeric">{format(item.amount_minor, item.currency)}</strong></summary>
            <div className="investment-expanded"><dl className="investment-facts"><div><dt>Security</dt><dd>{item.security_name ?? 'Not supplied'} {item.ticker && `(${item.ticker})`}</dd></div><div><dt>Quantity</dt><dd>{quantity(item.quantity)}</dd></div><div><dt>Execution price</dt><dd>{price(item.price, item.currency)}</dd></div><div><dt>Fees</dt><dd>{format(item.fees_minor, item.currency)}</dd></div></dl><ProviderDetails provider={item.provider} security={item.security} /></div></details>)}
          {activity?.total === 0 && <p className="empty">No investment activity matches this view. Sync activity if you haven’t loaded history yet.</p>}
          {activity && activity.total > 25 && <div className="pagination"><button className="secondary small" disabled={page === 1 || loading} onClick={() => setPage(value => value - 1)}>Previous</button><small>Page {page} of {Math.ceil(activity.total / 25)}</small><button className="secondary small" disabled={page * 25 >= activity.total || loading} onClick={() => setPage(value => value + 1)}>Next</button></div>}
          <details className="investment-history-help"><summary>History coverage</summary><p className="muted">{managed ? "History coverage varies by connection. View sync details in Bank sync." : <>Loaded range: {data.state?.activity_start ?? 'Not synced'} to {data.state?.activity_end ?? 'Not synced'}. Initial sync requests up to two years of available history. Later syncs reconcile the last seven days plus time since the previous sync. Reload history to check older corrections; older positions remain visible even when their purchase history is unavailable.</>}</p>{!managed && <button className="secondary small" disabled={busy} onClick={() => void sync(true, true)}>Reload available history</button>}</details>
        </>}
      </section>
      </div>
    </>}
    <section className="card investment-sync">
      <div className="section-heading"><div><h2>{demo?'Sample investments':'Broker-reported investments'}</h2><small>{managed ? demo?"Fictional accounts, separate from your saved finances.":"View sync times for each institution in Bank sync." : <>Holdings: {stamp(data.state?.holdings_at)} / Activity: {stamp(data.state?.activity_at)}</>}</small></div><span className="chip">{demo?'SAMPLE DATA':live ? 'LIVE DATA' : 'TEST MODE'}</span></div>
      <p className="muted">{demo?'Fictional holdings and activity for exploring the app. No bank connection is used.':'Values use the latest data reported by your broker. Holdings can update overnight.'}</p>
      <div className="investment-actions">{!managed && <><button className="primary" disabled={busy} onClick={() => void sync(false)}>Sync holdings</button><button className="secondary" disabled={busy || !data.accounts.length} onClick={() => void sync(true)}>Sync activity</button>
        </>}<button className="secondary" disabled={busy} onClick={openBank}>{demo?'About demo data':'Manage connection'}</button></div>
      {busy && <p role="status">Retrieving investment data…</p>}{error && <p className="notice" role="alert">{error}</p>}{message && <p className="notice" role="status">{message}</p>}
    </section>
    </div>
  </div>
}
