export type PositionValues = {
  cash_equivalent: boolean; currency: string | null; quantity: number | string | null;
  value_minor: number | null; cost_basis_minor: number | null; gain_minor: number | null
}
const finite = (value: number | null) => value !== null && Number.isFinite(value)
export const positiveUsdPosition = (item:PositionValues) => item.currency === 'USD' && finite(item.value_minor) && item.value_minor! > 0 && !(Number(item.quantity)<0)
export function positiveUsdHoldings(holdings: PositionValues[]) {
  return holdings.reduce((sum, item) => sum + (positiveUsdPosition(item) ? item.value_minor! : 0), 0)
}
export function positionMetrics(item: PositionValues, usdTotal: number) {
  const units = item.quantity === null || (typeof item.quantity === 'string' && !item.quantity.trim()) ? NaN : Number(item.quantity)
  const longPosition = !item.cash_equivalent && Number.isFinite(units) && units > 0
  const basis = item.cost_basis_minor
  const validBasis = finite(basis) && basis! >= 0
  const supportedCurrency = item.currency !== null && ['USD','CAD','EUR','GBP','AUD','CHF','JPY'].includes(item.currency)
  const averageCost = longPosition && validBasis && supportedCurrency ? basis! / (item.currency === 'JPY' ? 1 : 100) / units : null
  const gain = longPosition && validBasis && finite(item.gain_minor) ? item.gain_minor : null
  return {
    averageCost: averageCost !== null && Number.isFinite(averageCost) ? averageCost : null,
    gain,
    gainPercent: gain !== null && basis! > 0 ? gain / basis! * 100 : null,
    weightPercent: item.currency === 'USD' && finite(item.value_minor) && item.value_minor! >= 0 && !(units < 0) && Number.isFinite(usdTotal) && usdTotal > 0 ? item.value_minor! / usdTotal * 100 : null,
  }
}
