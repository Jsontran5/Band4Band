import {useState} from 'react'
import {Popover,PopoverContent,PopoverTitle,PopoverTrigger,PopoverClose} from '@ui-sdk/react/popover'
import {Icon} from './icons'
import {reportPeriodOptions,reportingCaption,type ReportingSelection} from './reportDates'

export function ReportingPeriod({value,month,today,onChange,scope='shared'}:{scope?:'shared'|'investments'|'net-worth';value:ReportingSelection;month:string;today:string;onChange:(value:ReportingSelection,month:string)=>void}) {
  const label=scope==='investments'?'Investment period':scope==='net-worth'?'Net worth period':'Reporting period'
  const [open,setOpen]=useState(false)
  const [draft,setDraft]=useState(value)
  const [draftMonth,setDraftMonth]=useState(month)
  const [error,setError]=useState('')
  return <Popover open={open} onOpenChange={next=>{if(next){setDraft({...value,start:value.start||(month+'-01'>today?today:month+'-01'),end:value.end||today});setDraftMonth(month);setError('')}setOpen(next)}}>
    <PopoverTrigger className="month-picker-trigger reporting-period-trigger" aria-label={label}><span className="month-picker-icon"><Icon name="calendar"/></span><span className="month-picker-caption"><small>{label}</small><strong>{reportingCaption(value,month,today)}</strong></span><Icon name="chevronDown"/></PopoverTrigger>
    <PopoverContent className="reporting-period-panel" align="end" sideOffset={8}><PopoverTitle>{label}</PopoverTitle>
      <form onSubmit={event=>{event.preventDefault();if(draft.period==='custom'&&(!draft.start||!draft.end||draft.start>draft.end||draft.end>today||(Date.parse(draft.end)-Date.parse(draft.start))/86400000>36600)){setError('Choose ordered dates ending no later than today, up to 100 years.');return}onChange(draft,draftMonth);setOpen(false)}}>
        <label>Date range<select aria-label="Report date range" value={draft.period} onChange={event=>setDraft({...draft,period:event.target.value as ReportingSelection['period']})}>{reportPeriodOptions.map(option=><option key={option.value} value={option.value}>{option.label}</option>)}</select></label>
        {draft.period==='month'&&<label>Month<input type="month" aria-label="Report month" min="0001-01" max="9999-12" required value={draftMonth} onChange={event=>setDraftMonth(event.target.value)}/></label>}
        {draft.period==='custom'&&<><label>From<input type="date" aria-label="Report start date" required max={draft.end||today} value={draft.start} onChange={event=>setDraft({...draft,start:event.target.value})}/></label><label>Through<input type="date" aria-label="Report end date" required min={draft.start} max={today} value={draft.end} onChange={event=>setDraft({...draft,end:event.target.value})}/></label></>}
        <p className="analytics-note">{scope==='investments'?'Applies to investment charts, activity, cash flow and every holding’s history. Defaults to all saved history. Other reports keep their own dates; balances and holdings are current.':scope==='net-worth'?'Applies only to net worth snapshots and banking estimates. Defaults to all saved history. Current balance totals and other reports keep their own dates.':'Shared by reports and the ledger. Net worth and investments keep their own periods; budgets use their own monthly plan.'}</p>
        {error&&<p role="alert">{error}</p>}<div className="inline-actions"><PopoverClose className="secondary" type="button">Cancel</PopoverClose><button className="primary" type="submit">Apply period</button></div>
      </form>
    </PopoverContent>
  </Popover>
}
