export type ReportPeriod = 'month' | 'last-month' | 'quarter' | 'last-quarter' | 'ytd' | 'last-year' | '12-months' | 'all' | 'custom'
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
  if (period === '12-months') return {start:stamp(month===12?year:year-1, month===12?1:month+1),end:today}
  return null
}
export const reportDateLabel = (value: string) => new Date(value+'T12:00:00').toLocaleDateString('en-US',{month:'short',day:'numeric',year:'numeric'})
