// B｜F3–F5 API client。金額一律是十進位字串，前端只顯示、不拿來運算。

export type Envelope<T> = { data: T; revision: number }

export type AccountType = 'deposit' | 'fx_deposit' | 'savings' | 'credit_card'

export type Account = {
  id: string
  bank_code: string
  type: AccountType
  currency: string
  balance: string
  available_amount: string
  connection_id: string | null
  source: 'manual' | 'mock'
  nickname: string | null
  as_of: string | null
  card_fee_rate: string | null
  card_reward_rate: string | null
  bank_id: string | null
  card_product_id: string | null
  statement_day: number | null
  payment_due_day: number | null
  start_date: string | null
  maturity_date: string | null
  interest_rate: string | null
  auto_renew: boolean | null
  reserved_amount: string | null
  note: string | null
  /** 信用卡是否已開啟國外／網路交易；null＝未填 */
  foreign_txn_enabled?: boolean | null
  /** 外幣帳戶的平均買入匯率 */
  avg_cost_rate?: string | null
  status: 'active' | 'revoked' | 'expired'
  is_mock: boolean
}

export type Connection = {
  id: string
  bank_code: string
  scope: string[]
  status: 'active' | 'revoked' | 'expired'
  expires_at: string | null
  last_synced_at: string | null
  is_mock: boolean
}

export type FundingSummary = {
  balances_by_currency: Record<string, string>
  credit_limits: { account_id: string; currency: string; available_amount: string }[]
  accounts: Account[]
  connections: Connection[]
  excluded_account_ids: string[]
  /** 未到期定存：現在不能用，到期後才算 */
  locked_deposits?: { account_id: string; currency: string; amount: string; maturity_date: string }[]
  reserved_by_currency?: Record<string, string>
}

export type Verification = 'official' | 'secondary' | 'mock'

export type BankRate = {
  bank_id: string
  currency: string
  spot_buy: string | null
  spot_sell: string | null
  cash_buy: string | null
  cash_sell: string | null
  board_time: string | null
  fetched_at: string
  source_url: string
}

export type BankRef = {
  id: string
  name: string
  short_name: string
  rates: BankRate[]
  rate_source_url: string | null
  rate_auto_update: boolean
  rate_unavailable_reason: string | null
  wire_unavailable_reason?: string | null
  wire: null | {
    channel: string
    fee_rate: string
    fee_min_twd: string
    fee_max_twd: string
    cable_fee_twd: string
    full_amount_extra_twd?: string | null
    verification: Verification
    source_url: string
    note: string
    source_check?: { status: string; checked_at: string } | null
  }
}

export type CardRef = {
  id: string
  bank_id: string
  name: string
  overseas_fee_rate: string | null
  reward_rate: string | null
  reward_note: string
  /** true：海外線上消費也回饋；false：只限實體；null：來源沒寫 */
  online_overseas_reward?: boolean | null
  valid_until?: string | null
  verification: Verification
  source_urls: string[]
}

export type ReferenceBanks = {
  checked_at: string
  disclaimer: string
  verification_levels: Record<Verification, string>
  banks: BankRef[]
  cards?: CardRef[]
  rates_fetched_at: string | null
  rates_mode: string
  rates_ttl_seconds: number
  card_note?: string | null
}

export type AllocationData = {
  allocations: { obligation_id: string; account_id: string; currency: string; amount: string; plan_revision: number }[]
  gaps: { obligation_id: string; currency: string; amount: string }[]
  net_amounts: Record<string, string>
  revision: number
}

export type CashflowItem = {
  source?: 'obligation' | 'fx_step'
  obligation_id?: string
  income_id?: string
  name?: string
  method?: string
  currency: string
  amount: string
  twd_low: string
  twd_high: string
  date?: string
  status?: 'confirmed' | 'expected'
  condition?: string | null
}

export type CashflowMonth = {
  month: string
  outflows: CashflowItem[]
  inflows: CashflowItem[]
  outflow_twd_low: string
  outflow_twd_high: string
  inflow_twd_confirmed: string
  inflow_twd_expected: string
  end_balance_twd: string
  end_balance_twd_with_expected: string
  shortfall_twd: string
}

/** 帳戶變更後 B 通知 C 重新規劃的結果。skipped＝還沒有待付款項。 */
export type PlanUpdate =
  | { status: 'updated'; event_id: string; run_id?: string; changed_fields: string[] }
  | { status: 'failed'; event_id: string; error_code: string }
  | { status: 'skipped'; reason: string }

export type RateQuote = {
  currency: string
  bid: string
  ask: string
  provider: string
  source?: string
  as_of: string
  is_mock: boolean
}

export type Cashflow = {
  /** C 已儲存的換匯計畫；stale＝款項已更新、計畫尚未重算 */
  fx_plan?: { used: boolean; stale: boolean; revision: number | null; risk_profile: string | null; step_count?: number }
  rates?: RateQuote[]
  opening_balance_twd: string
  months: CashflowMonth[]
  gaps: { month: string; shortfall_twd: string }[]
  feasible: boolean
  beyond_window: (CashflowItem & { month: string; kind: string })[]
  unscheduled_incomes: CashflowItem[]
  assumptions: string[]
  revision: number
}

export type Obligation = {
  id: string
  name: string
  currency: string
  gross_amount: string
  net_amount: string
  due_date: string
  latest_send_date: string
  allowed_methods: string[]
  status: string
}

export type PaymentOption = {
  id: string
  obligation_id: string
  method: 'wire' | 'card' | 'third_party' | 'ach' | string
  provider: string
  eligible: boolean
  reason: string | null
  cost_twd: string | null
  new_cash_twd: string | null
  fee_breakdown: Record<string, string>
  arrival_business_days: number | null
  latest_send_date: string | null
  offer_applied: boolean
  is_mock: boolean
  as_of: string | null
  rank: number | null
  delta_vs_best_twd: string | null
  notes?: string[]
  rate_source?: string | null
  needs_new_account?: boolean
}

export type ExistingFx = {
  currency: string
  amount: string
  sources: { account_id: string; name: string | null; amount: string; avg_cost_rate: string | null }[]
  value_rate: string | null
  basis: 'replacement' | 'sell_back' | null
  basis_source: string | null
  avg_cost_rate: string | null
  gain_vs_cost_twd: string | null
  hold_vs_spend?: { fx_interest_rate: string; twd_interest_rate: string; annual_extra_interest_twd: string
    spread_cost_twd: string; breakeven_months: string | null; verdict: string } | null
}

export type LockedFx = {
  account_id: string
  name: string | null
  amount: string
  maturity_date: string
  interest_rate: string | null
  elapsed_days: number
  penalty_fx: string
  forgone_interest_fx: string
  penalty_twd: string | null
  forgone_interest_twd: string | null
  break_cost_twd?: string | null
  keep_cost_twd?: string | null
  verdict?: string | null
}

export type Transaction = { date: string; description: string; amount: string; currency: string }

export type PaymentSelection = {
  obligation_id: string
  option_id: string
  method: string
  provider: string
  cost_twd: string
  new_cash_twd: string
  arrival_business_days: number
  latest_send_date: string
  offer_applied: boolean
  plan_revision: number
  funding_revision: number
  selected_at: string | null
  /** 已選方案不在目前可行清單或成本已變 */
  stale?: boolean
}

export type OptionsData = {
  eligible_options: PaymentOption[]
  ineligible_options: PaymentOption[]
  revision: number
  funding_revision?: number
  huanan_linked?: boolean
  /** 未連結華南且華南比可用方案都便宜時才有：連結後可省多少 */
  partner_offer?: { option: PaymentOption; savings_twd: string | null; requires_link: true } | null
  selection?: PaymentSelection | null
  existing_fx?: ExistingFx | null
  locked_fx?: LockedFx[]
}

export class ApiError extends Error {
  constructor(message: string, readonly status: number) { super(message) }
}

export async function api<T>(path: string, init?: RequestInit): Promise<Envelope<T>> {
  const response = await fetch(`/api/v1${path}`, {
    credentials: 'same-origin',
    ...init,
    headers: init?.body ? { 'Content-Type': 'application/json', ...init.headers } : init?.headers,
  })
  const payload = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = payload?.error?.message
    const message = typeof detail === 'string' ? detail
      : response.status === 401 ? '示範工作階段已失效，請重新整理頁面。'
      : response.status === 422 ? '輸入格式不正確，請檢查欄位。'
      : '無法連線到 API，請稍後再試。'
    throw new ApiError(message, response.status)
  }
  return payload as Envelope<T>
}

export const methodNames: Record<string, string> = {
  wire: '國際電匯',
  card: '信用卡',
  third_party: '第三方支付',
  ach: 'ACH 轉帳',
}

export const accountTypeNames: Record<AccountType, string> = {
  deposit: '台幣／活期存款',
  fx_deposit: '外幣存款',
  savings: '定存／儲蓄',
  credit_card: '信用卡',
}

/** 金額字串加千分位，不轉 number，避免精度問題。 */
export function money(value: string | null | undefined, currency?: string): string {
  if (value === null || value === undefined || value === '') return '—'
  const negative = value.startsWith('-')
  const [whole, fraction] = (negative ? value.slice(1) : value).split('.')
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',')
  const text = `${negative ? '−' : ''}${grouped}${fraction ? `.${fraction}` : ''}`
  return currency ? `${currency} ${text}` : text
}

export function isPositive(value: string | null | undefined): boolean {
  return !!value && !value.startsWith('-') && /[1-9]/.test(value)
}

/** ISO 時間轉成使用者當地日期（YYYY-MM-DD）。 */
export function localDate(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso.slice(0, 10) : d.toLocaleDateString('sv-SE')
}

/** 匯率來源 fixture 是示範資料，畫面上不要直接顯示代號。 */
export function providerName(provider: string): string {
  return provider === 'fixture' ? '示範匯率（非真實報價）' : provider
}

export const verificationNames: Record<Verification, string> = {
  official: '官網資料',
  secondary: '第三方整理・待核對',
  mock: '模擬值',
}

/** 小數比率字串（"0.015"）轉成百分比文字（"1.5"），只做字串位移、不轉 float。 */
export function rateToPercent(rate: string | null | undefined): string {
  if (rate === null || rate === undefined || rate === '') return ''
  const [whole, fraction = ''] = rate.split('.')
  const digits = whole + fraction.padEnd(2, '0')
  const intPart = digits.slice(0, whole.length + 2).replace(/^0+(?=\d)/, '')
  const rest = digits.slice(whole.length + 2).replace(/0+$/, '')
  return rest ? `${intPart}.${rest}` : intPart
}

/** 百分比文字（"1.5"）轉成小數比率字串（"0.015"）；格式不對回 null。 */
export function percentToRate(percent: string): string | null {
  const text = percent.trim()
  if (!/^\d+(\.\d+)?$/.test(text)) return null
  const [whole, fraction = ''] = text.split('.')
  const padded = whole.padStart(3, '0')
  const intPart = padded.slice(0, -2).replace(/^0+(?=\d)/, '')
  const decimals = (padded.slice(-2) + fraction).replace(/0+$/, '')
  return decimals ? `${intPart}.${decimals}` : intPart
}
