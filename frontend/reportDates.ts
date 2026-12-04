export type ReportPeriod = 'month' | 'last-month' | 'quarter' | 'last-quarter' | 'ytd' | 'last-year' | '12-months' | 'all' | 'custom'
export type ReportingSelection = {period:ReportPeriod;start:string;end:string}
export type DateBounds = {start?:string;end?:string}
export const reportPeriodOptions:{value:ReportPeriod;label:string}[]=[{value:'month',label:'Selected month'},{value:'last-month',label:'Last month'},{value:'quarter',label:'This quarter'},{value:'last-quarter',label:'Last quarter'},{value:'ytd',label:'Year to date'},{value:'last-year',label:'Last year'},{value:'12-months',label:'Last 12 months'},{value:'all',label:'All time'},{value:'custom',label:'Custom dates'}]
export function reportDates(period: ReportPeriod, today: string): { start: string; end: string } | null {
  const [year, month] = today.split('-').map(Number)
  const stamp = (y: number, m: number, d = 1) => `${String(y).padStart(4,'0')}-${String(m).padStart(2,'0')}-${String(d).padStart(2,'0')}`
  const before = (y: number, m: number) => {
    const date = new Date(0); date.setFullYear(y, m - 1, 0); date.setHours(12)
    return stamp(date.getFullYear(), date.getMonth()+1, date.getDate())
  }
  const quarter = Math.floor((month-1)/3)*3+1
  if (period === 'last-month') return {start: month===1?stamp(year-1,12):stamp(year,month-1),end:before(year,month)}
  if (period === 'quarter') return {start:stamp(year,quarter),end:today}
  if (period === 'last-quarter') return {start:quarter===1?stamp(year-1,10):stamp(year,quarter-3),end:before(year,quarter)}
  if (period === 'ytd') return {start:stamp(year,1),end:today}
  if (period === 'last-year') return {start:stamp(year-1,1),end:stamp(year-1,12,31)}
  if (period === '12-months') {
    const anniversary = new Date(0)
    anniversary.setFullYear(year-1,month-1,Math.min(Number(today.slice(8)),Number(before(year-1,month+1).slice(8))))
    anniversary.setHours(12)
    anniversary.setDate(anniversary.getDate()+1)
    return {start:stamp(anniversary.getFullYear(),anniversary.getMonth()+1,anniversary.getDate()),end:today}
  }
  return null
}
export const reportDateLabel = (value: string) => new Date(value+'T12:00:00').toLocaleDateString('en-US',{month:'short',day:'numeric',year:'numeric'})
export function reportingBounds(selection:ReportingSelection,month:string,today:string):DateBounds {
  if(selection.period==='all') return {}
  if(selection.period==='custom') return {start:selection.start,end:selection.end}
  if(selection.period==='month') {
    const [year,m]=month.split('-').map(Number)
    const end=new Date(0);end.setFullYear(year,m,0);end.setHours(12)
    return {start:month+'-01',end:month+'-'+String(end.getDate()).padStart(2,'0')}
  }
  return reportDates(selection.period,today)??{}
}
export function reportingCaption(selection:ReportingSelection,month:string,today:string) {
  if(selection.period==='all')return 'All saved history'
  if(selection.period==='month')return new Date(month+'-02T12:00:00').toLocaleDateString('en-US',{month:'long',year:'numeric'})
  const bounds=reportingBounds(selection,month,today)
  return bounds.start&&bounds.end?`${reportDateLabel(bounds.start)} – ${reportDateLabel(bounds.end)}`:'Choose dates'
}
export function dateInPeriod(day:string,bounds:DateBounds) {return (!bounds.start||day>=bounds.start)&&(!bounds.end||day<=bounds.end)}
