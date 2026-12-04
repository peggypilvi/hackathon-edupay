import { money } from '../funding/api'
import './quote.css'

export type WireQuote = {
  cost_twd: string | null
  new_cash_twd: string | null
  eligible: boolean
  reason: string | null
  fee_breakdown?: Partial<Record<FeeKey, string>>
  arrival_business_days: number | null
  latest_send_date: string | null
}

const feeRows = [
  ['fx_value_twd', '應繳金額折合台幣'],
  ['wire_fee_twd', '匯款手續費'],
  ['cable_fee_twd', '郵電費'],
  ['intermediary_fee_twd', '中轉行費'],
] as const

type FeeKey = typeof feeRows[number][0] | 'existing_fx_used'

export function QuoteDetails({ quote }: { quote: WireQuote }) {
  if (!quote.eligible || quote.cost_twd === null) return null

  const fees = quote.fee_breakdown
  const hasFees = feeRows.some(([key]) => fees?.[key] != null)
  return <div className="huanan-quote">
    <dl className="huanan-quote-totals">
      <div><dt>預估總成本</dt><dd>{money(quote.cost_twd, 'TWD')}</dd></div>
      {quote.new_cash_twd != null && <div>
        <dt>這次需新準備</dt><dd>{money(quote.new_cash_twd, 'TWD')}</dd>
      </div>}
    </dl>
    <dl className="huanan-quote-meta">
      {quote.arrival_business_days != null &&
        <div><dt>預估到帳時間</dt><dd>{quote.arrival_business_days} 個營業日</dd></div>}
      {quote.latest_send_date &&
        <div><dt>最晚匯出日</dt><dd><time dateTime={quote.latest_send_date}>{quote.latest_send_date}</time></dd></div>}
    </dl>
    {/* 費用細項收進下拉選單，表格只留總額與時間 */}
    {(hasFees || fees?.existing_fx_used != null) && <details className="huanan-quote-more">
      <summary>費用明細</summary>
    {hasFees && <dl className="huanan-quote-fees" aria-label="費用明細">
      {feeRows.map(([key, label]) => {
        const value = fees?.[key]
        return value == null ? null : <div key={key}><dt>{label}</dt><dd>{money(value, 'TWD')}</dd></div>
      })}
    </dl>}
    {fees?.existing_fx_used != null && <dl className="huanan-quote-meta">
      <div><dt>已分配的美元</dt><dd>{money(fees.existing_fx_used, 'USD')}</dd></div></dl>}
    </details>}
  </div>
}
