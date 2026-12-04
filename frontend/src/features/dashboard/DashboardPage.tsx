import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  api, methodNames, money, type Cashflow, type FundingSummary, type Obligation, type OptionsData, type PaymentOption,
} from '../funding/api'
import type { AppNotification, FxPlan, PlanStep } from '../fx/api'
import './dashboard.css'

/** 總覽：每筆款項從 A 文件 → B 資金與付款方式 → C 換匯 → D 華南付款串成一條線（全部讀即時 API）。 */

type Data = {
  obligations: Obligation[]
  summary: FundingSummary | null
  cashflow: Cashflow | null
  plans: FxPlan[]
  notifications: AppNotification[]
  options: Record<string, OptionsData | null>
  sent: Record<string, string>
}
type State = { status: 'loading' } | { status: 'error' } | { status: 'ready'; data: Data }
type StepState = 'done' | 'todo' | 'warn'

const PAID = ['sent', 'received']
const statusText: Record<string, string> = {
  funding_pending: '待備款', funding_partial: '部分備款', ready: '可付款', sent: '已匯出', received: '已收款',
}
const soft = async <T,>(path: string): Promise<T | null> => api<T>(path).then((r) => r.data).catch(() => null)

async function load(): Promise<Data> {
  const [obligations, summary, cashflow, plans, notifications, transactions] = await Promise.all([
    api<Obligation[]>('/obligations').then((r) => r.data),
    soft<FundingSummary>('/funding/summary'), soft<Cashflow>('/cashflow'),
    soft<FxPlan[]>('/fx/plans'), soft<AppNotification[]>('/notifications'),
    soft<{ obligation_id: string; receipt_status: string }[]>('/huanan/transactions'),
  ])
  const sent = Object.fromEntries((transactions ?? []).map((t) => [t.obligation_id,
    t.receipt_status === 'received' ? '已收款' : t.receipt_status === 'needs_review' ? '待核對' : '已模擬匯出']))
  const open = obligations.filter((o) => !PAID.includes(o.status))
  const pairs = await Promise.all(open.map(async (o) => [o.id, await soft<OptionsData>(`/obligations/${o.id}/options`)] as const))
  return { obligations, summary, cashflow, plans: plans ?? [], notifications: notifications ?? [], options: Object.fromEntries(pairs), sent }
}

function Step({ n, title, to, state, main, sub }: {
  n: number; title: string; to: string; state: StepState; main: string; sub?: string
}) {
  return <Link to={to} className={`d-step d-${state}`}>
    <span className="d-step-head"><i>{state === 'done' ? '✓' : n}</i>{title}</span>
    <strong>{main}</strong>{sub && <small>{sub}</small>}
  </Link>
}

/** 非華南電匯（其他銀行電匯、刷卡、第三方支付）：使用者付完後按「我已付款」，B 依選定方案扣餘額。 */
function PayStep({ o, method, onPaid }: { o: Obligation; method: string; onPaid: () => void }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function pay() {
    if (!window.confirm(`確認已用「${method}」付清 ${o.name}？會依這個方式扣除帳戶餘額。`)) return
    setBusy(true); setError('')
    try { await api(`/obligations/${o.id}/paid`, { method: 'POST' }); onPaid() }
    catch (caught) { setError(caught instanceof Error ? caught.message : '標記失敗，請重試。'); setBusy(false) }
  }
  return <div className="d-step d-todo">
    <span className="d-step-head"><i>5</i>付款</span>
    <strong>{o.latest_send_date} 前付款</strong>
    <button type="button" className="d-pay" disabled={busy} onClick={() => void pay()}>{busy ? '處理中…' : '我已付款'}</button>
    {error && <small role="alert">{error}</small>}
  </div>
}

function Flow({ o, options, steps, today, sent, onPaid }: { o: Obligation; options: OptionsData | null | undefined; steps: PlanStep[]; today: string; sent?: string; onPaid: () => void }) {
  const paid = PAID.includes(o.status) || !!sent
  const sel = options?.selection ?? null
  const best: PaymentOption | undefined = options?.eligible_options?.[0]
  const fxUsed = best?.fee_breakdown?.existing_fx_used
  const newCash = sel?.new_cash_twd ?? best?.new_cash_twd
  const method = sel ? `${sel.provider}・${methodNames[sel.method] ?? sel.method}` : best ? `${best.provider}・${methodNames[best.method] ?? best.method}` : paid ? '已完成' : '沒有可行方案'
  const next = steps.find((s) => s.date >= today) ?? steps[steps.length - 1]
  const needsFx = sel ? sel.method === 'wire' : best?.method === 'wire'
  return <li className="d-flow">
    <div className="d-flow-title">
      <strong>{o.name}</strong>
      <span>{money(o.net_amount, o.currency)}・截止 {o.due_date}</span>
      <span className={paid ? 'd-badge d-badge-ok' : 'd-badge'}>{paid ? (o.status === 'received' ? '已收款' : '已付款') : statusText[o.status] ?? o.status}</span>
    </div>
    <div className="d-steps">
      <Step n={1} title="繳費文件" to="/payments" state="done" main={money(o.net_amount, o.currency)}
        sub={o.gross_amount !== o.net_amount ? `原 ${money(o.gross_amount)}，已扣抵` : `最晚匯出 ${o.latest_send_date}`} />
      <Step n={2} title="資金" to="/funding" state={paid ? 'done' : fxUsed && fxUsed !== '0' ? 'done' : 'todo'}
        main={fxUsed && fxUsed !== '0' ? `先用既有 ${money(fxUsed, o.currency)}` : paid && !options ? '已扣款' : '沒有既有外幣'}
        sub={newCash ? `要拿出 ${money(newCash, 'TWD')}` : undefined} />
      <Step n={3} title="付款方式" to="/comparison" state={paid || sel ? 'done' : 'todo'}
        main={method} sub={sel ? `已選定・${money(sel.cost_twd, 'TWD')}` : best?.cost_twd ? `建議・${money(best.cost_twd, 'TWD')}` : undefined} />
      <Step n={4} title="換匯" to="/fx" state={paid ? 'done' : !needsFx ? 'done' : steps.length ? 'todo' : 'warn'}
        main={!needsFx ? '不需換匯' : next ? `下次 ${next.date}` : '尚未規劃'}
        sub={needsFx && next ? `${money(next.amount, o.currency)}・${next.bank_name ?? ''}・共 ${steps.length} 批` : undefined} />
      {paid || !sel || sel.offer_applied
        ? <Step n={5} title="付款" to={paid || sel ? `/huanan?obligation=${o.id}` : '/comparison'} state={paid ? 'done' : 'todo'}
            main={paid ? (sent ?? '已付款') : sel ? '華南匯款草稿' : '先選付款方式'}
            sub={paid ? (o.status === 'received' ? '已收款' : '已扣帳戶餘額') : sel ? '確認後自動扣款' : `${o.latest_send_date} 前`} />
        : <PayStep o={o} method={method} onPaid={onPaid} />}
    </div>
  </li>
}

export function DashboardPage() {
  const [state, setState] = useState<State>({ status: 'loading' })
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    let alive = true
    load().then((data) => alive && setState({ status: 'ready', data })).catch(() => alive && setState({ status: 'error' }))
    return () => { alive = false }
  }, [attempt])

  if (state.status === 'loading') return <p role="status">載入中…</p>
  if (state.status === 'error') return <div role="alert"><p>無法載入資料。</p>
    <button className="button" onClick={() => { setState({ status: 'loading' }); setAttempt(attempt + 1) }}>重新載入</button></div>

  const { obligations, summary, cashflow, plans, notifications, options, sent } = state.data
  const today = new Date().toLocaleDateString('sv-SE')
  const open = obligations.filter((o) => !PAID.includes(o.status)).sort((a, b) => a.due_date.localeCompare(b.due_date))
  const done = obligations.filter((o) => PAID.includes(o.status))
  const steps = plans.flatMap((p) => p.steps)
  const rate = plans[0]?.rate ?? cashflow?.rates?.[0] ?? null
  const gap = cashflow?.gaps?.[0]
  const unread = notifications.filter((n) => !n.read_at)
  const balances = Object.entries(summary?.balances_by_currency ?? {})

  return <div className="d-page">
    <div className="d-tiles">
      <Link to="/payments" className="d-tile"><span>待付款</span><strong>{open.length} 筆</strong>
        <small>{open[0] ? `最近截止 ${open[0].due_date}` : obligations.length ? '全部完成' : '尚無款項'}</small></Link>
      <Link to="/funding" className="d-tile"><span>可用資金</span>
        <strong>{balances.length ? balances.map(([c, v]) => money(v, c)).join('・') : '尚未連結'}</strong></Link>
      <Link to="/funding" className={gap ? 'd-tile d-tile-warn' : 'd-tile'}><span>台幣缺口</span>
        <strong>{gap ? money(gap.shortfall_twd, 'TWD') : '無'}</strong>{gap && <small>{gap.month}</small>}</Link>
      <Link to="/fx" className="d-tile"><span>美元賣出價</span><strong>{rate?.ask ?? '—'}</strong>
        <small>{steps.length ? `${steps.length} 批換匯` : '尚未規劃'}</small></Link>
      <Link to="/notifications" className={unread.length ? 'd-tile d-tile-warn' : 'd-tile'}><span>AI 通知</span>
        <strong>{unread.length} 則未讀</strong></Link>
    </div>

    <section className="panel d-panel">
      <h2>繳費進度</h2>
      {obligations.length === 0 ? <p>還沒有款項。<Link to="/payments">上傳繳費文件</Link></p> :
        <ul className="d-flows">
          {[...open, ...done].map((o) => <Flow key={o.id} o={o} options={options[o.id]} today={today} sent={sent[o.id]}
            onPaid={() => setAttempt(attempt + 1)}
            steps={steps.filter((s) => s.obligation_id === o.id)} />)}
        </ul>}
    </section>

    {unread.length > 0 && <section className="panel d-panel">
      <h2>最新通知</h2>
      <ul className="records">{unread.slice(0, 3).map((n) => <li key={n.id}>
        <div><strong>{n.title}</strong><small>{n.old_summary} → {n.new_summary}</small></div>
        <Link to="/notifications">查看</Link></li>)}</ul>
    </section>}
  </div>
}
