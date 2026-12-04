// C｜F6/F7 API client。金額與匯率一律是十進位字串，前端只顯示、不拿來運算。

export type Envelope<T> = { data: T; revision: number }

export type RiskProfile = 'conservative' | 'balanced' | 'aggressive'

export const riskProfiles: { value: RiskProfile; label: string; hint: string }[] = [
  { value: 'conservative', label: '保守', hint: '盡早換完大部分，降低等待期間的匯率風險' },
  { value: 'balanced', label: '平衡', hint: '在剩餘期間平均分三批' },
  { value: 'aggressive', label: '積極', hint: '分四批、較晚換最大一批，附歷史低檔參考價' },
]

export type Rate = {
  currency: string
  bid: string
  ask: string
  provider: string
  source: 'fixture' | 'demo_event' | 'bank_board_average' | string
  as_of: string
  is_mock: boolean
  event_id?: string | null
  bank_count?: number
  base_ask?: string | null
  base_source?: string | null
  reference?: { mid: string; provider: string; as_of: string; used_for_calculation: false } | null
}

export type FxRange = {
  available: boolean
  window_days: number
  from?: string
  to?: string
  mean?: string
  stdev?: string
  min?: string
  max?: string
  p10?: string
  p25?: string
  p90?: string
  low?: string
  high?: string
  current_ask?: string | null
  current_percentile_position?: string | null
  disclaimer?: string
  reason?: string
}

export type History = {
  currency: string
  points: { date: string; bid: string; ask: string; mid?: string }[]
  provider: string | null
  is_mock: boolean
  source?: 'cbc' | 'synthetic' | null
  series?: string
  source_url?: string
  data_until?: string
  note: string
  current: Rate | null
  range: FxRange
}

export type ForecastPoint = {
  date: string; mid: string; low: string; high: string; ask: string; ask_low: string; ask_high: string
  institutions: string[]
}
export type Forecast = {
  currency: string
  available: boolean
  reason?: string
  confidence?: string
  base?: { date: string; mid: string; source: 'esun' | 'cbc_close' }
  points: ForecastPoint[]
  sources?: { name: string; kind: 'daily' | 'quarterly' | 'statistics'; published: string; detail: string; url: string }[]
  method?: string
  disclaimer?: string
}

export type PlanStep = {
  date: string
  amount: string
  reason: string
  obligation_id: string
  latest_safe_date: string
  trigger_ask: string | null
  urgent: boolean
  twd_low: string | null
  twd_high: string | null
  bank_id?: string | null
  bank_name?: string | null
  bank_source?: 'selected' | 'cheapest' | string | null
}

export type PlanWarning = { code: string; message: string; obligation_id?: string }

export type FxPlan = {
  id?: string
  currency: string
  required_amount: string
  steps: PlanStep[]
  risk_profile: RiskProfile
  risk_label?: string
  revision: number
  as_of: string | null
  rate: Rate | null
  range: FxRange
  warnings: PlanWarning[]
  twd_estimate_low?: string | null
  twd_estimate_high?: string | null
  stored: boolean
}

export type Change = { field: string; label: string; old: string | null; new: string | null }

export type AppNotification = {
  id: string
  event_id: string
  type: string
  title: string
  old_summary: string
  new_summary: string
  action: string
  explanation: string | null
  changes: Change[]
  severity: 'info' | 'warning'
  read_at: string | null
  revision: number
  created_at: string | null
  is_mock: true
}

export type ReplanResult = {
  run_id: string
  event_id: string
  status: 'completed'
  changed_fields: string[]
  plans: FxPlan[]
  notifications: AppNotification[]
  tool_calls: { name: string; owner: string }[]
  reasoner: string
  explanation: string
  revision: number
  deduplicated: boolean
}

export type AgentRun = {
  id: string
  event_id: string
  event_type: string
  revision: number
  status: 'running' | 'completed' | 'failed'
  tool_names: string[]
  error_code: string | null
  attempts: number
  reasoner: string
  created_at: string | null
}

export class ApiError extends Error {
  constructor(message: string, readonly status: number, readonly code?: string) { super(message) }
}

export async function api<T>(path: string, init?: RequestInit): Promise<Envelope<T>> {
  const response = await fetch(`/api/v1${path}`, {
    credentials: 'same-origin',
    ...init,
    headers: init?.body ? { 'Content-Type': 'application/json', ...init.headers } : init?.headers,
  })
  const payload = await response.json().catch(() => null)
  if (!response.ok) {
    const error = payload?.error
    const message = typeof error?.message === 'string' ? error.message
      : response.status === 401 ? '示範工作階段已失效，請重新整理頁面。'
      : response.status === 422 ? '輸入格式不正確，請檢查欄位。'
      : '無法連線到 API，請稍後再試。'
    throw new ApiError(message, response.status, error?.code)
  }
  return payload as Envelope<T>
}

const post = (body: unknown): RequestInit => ({ method: 'POST', body: JSON.stringify(body) })

export const getRates = () => api<Rate[]>('/fx/rates?currency=USD')
export const getHistory = (days = 1500) => api<History>(`/fx/history?currency=USD&days=${days}`)
export const getForecast = (days = 260) => api<Forecast>(`/fx/forecast?currency=USD&days=${days}`)
export const getPlans = (profile?: RiskProfile) =>
  api<FxPlan[]>(profile ? `/fx/plans?risk_profile=${profile}` : '/fx/plans')
export const getNotifications = () => api<AppNotification[]>('/notifications')
export const getRuns = () => api<AgentRun[]>('/agent/runs')
export const markRead = (id: string) => api<AppNotification>(`/notifications/${id}/read`, post({}))
export const processPending = (risk_profile?: RiskProfile) =>
  api<{ event_id: string; status: string }[]>('/agent/replan/pending', post({ risk_profile }))
export const createFxEvent = (ask: string) =>
  api<{ event_id: string; revision: number; rate: Rate }>('/demo/fx-event', post({ currency: 'USD', ask }))
export const replan = (event_id: string, type: string, expected_revision: number, risk_profile?: RiskProfile) =>
  api<ReplanResult>('/agent/replan', post({ event_id, type, expected_revision, risk_profile }))

export function newEventId(prefix: string): string {
  const random = globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(16).slice(2)}`
  return `${prefix}-${random}`.slice(0, 64)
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

export function localTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString('zh-TW', { hour12: false })
}

export function errorText(caught: unknown): string {
  return caught instanceof Error ? caught.message : '發生未預期的錯誤。'
}

export const toolNames: Record<string, string> = {
  read_payment_obligations: 'A 讀取款項',
  read_funding_allocation: 'B 讀取資金分配',
  read_exchange_rates: 'C 讀取匯率',
  compute_fx_range: 'C 計算歷史區間',
  build_fx_plan: 'C 產生換匯步驟',
  check_cashflow: 'B 檢查現金流',
  read_huanan_quote: 'D 華南報價比較',
}

export const eventNames: Record<string, string> = {
  document_confirmed: '文件確認',
  fx_changed: '匯率變動',
  funding_changed: '帳戶或資金變動',
  obligation_edited: '款項修改',
  selection_changed: '付款方案變更',
  manual_refresh: '手動重新規劃',
  funding_gap: '資金缺口',
  rate_trigger: '匯率提示',
}
