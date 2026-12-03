import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import {
  createFxEvent, errorText, getHistory, getPlans, localTime, money, newEventId, processPending, replan,
  riskProfiles, type FxPlan, type History, type Rate, type ReplanResult, type RiskProfile,
} from './api'
import './fx.css'

type Load<T> = { status: 'loading' } | { status: 'error'; message: string } | { status: 'ready'; data: T }
type PlanData = { plans: FxPlan[]; revision: number }

function Retry({ message, onRetry }: { message: string; onRetry: () => void }) {
  return <div role="alert" className="c-error"><p>{message}</p>
    <button type="button" className="c-secondary" onClick={onRetry}>重新載入</button></div>
}

// ---------------------------------------------------------------- 匯率與歷史區間

/** 只用於畫圖座標；權威數字一律顯示 API 回傳的字串。 */
function Chart({ history }: { history: History }) {
  const points = history.points
  if (points.length < 2) return <p className="c-muted">沒有足夠的歷史資料可畫圖。</p>
  const { range } = history
  const asks = points.map((p) => Number(p.ask))
  const current = history.current ? Number(history.current.ask) : null
  const values = [...asks, ...(current !== null ? [current] : [])]
  const min = Math.min(...values) - 0.05
  const max = Math.max(...values) + 0.05
  const w = 640, h = 220, pad = 8
  const x = (i: number) => pad + (i / (points.length - 1)) * (w - pad * 2)
  const y = (v: number) => pad + (1 - (v - min) / (max - min)) * (h - pad * 2)
  const line = asks.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(' ')
  const band = range.available && range.p10 && range.p90
    ? { top: y(Number(range.p90)), bottom: y(Number(range.p10)) } : null
  return <figure className="c-chart">
    <svg viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" role="img"
      aria-label={`${history.currency}/TWD 賣出價近 ${points.length} 個營業日走勢`}>
      {band && <rect x={pad} y={band.top} width={w - pad * 2} height={Math.max(1, band.bottom - band.top)}
        className="c-band" />}
      <path d={line} className="c-line" vectorEffect="non-scaling-stroke" />
      {current !== null && <line x1={pad} x2={w - pad} y1={y(current)} y2={y(current)} className="c-current" vectorEffect="non-scaling-stroke" />}
    </svg>
    <figcaption>
      <span><i className="c-key c-key-line" />賣出價（合成示範資料）</span>
      {band && <span><i className="c-key c-key-band" />P10–P90 區間</span>}
      {current !== null && <span><i className="c-key c-key-current" />目前報價 {history.current?.ask}</span>}
      <span>{points[0].date} – {points[points.length - 1].date}</span>
    </figcaption>
  </figure>
}

function rateSource(rate: Rate): string {
  if (rate.source === 'demo_event') return '示範匯率事件（模擬）'
  if (rate.source === 'bank_board_average') return `${rate.provider}（計算基準）`
  return '示範匯率（離線，非真實報價）'
}

function RatePanel({ history }: { history: History }) {
  const { current, range } = history
  const real = current?.source === 'bank_board_average'
  return <section className="c-panel">
    <div className="c-head"><h2>USD / TWD 匯率</h2>
      <span className={real ? 'c-tag' : 'c-tag c-tag-warn'}>{real ? '官網牌告' : '模擬資料'}</span></div>
    {current ? <div className="c-tiles">
      <div className="c-tile"><span>銀行賣出價（換美元用）</span><strong>{current.ask}</strong></div>
      <div className="c-tile"><span>銀行買入價</span><strong>{current.bid}</strong></div>
      <div className="c-tile"><span>資料時間</span><strong className="c-small">{localTime(current.as_of)}</strong>
        <small>{rateSource(current)}</small></div>
      {current.reference && <div className="c-tile c-tile-ref"><span>公開中間價（僅供參考，不用於計算）</span>
        <strong>{current.reference.mid}</strong><small>{current.reference.provider}</small></div>}
    </div> : <p className="c-muted">目前沒有 USD 匯率。</p>}
    <Chart history={history} />
    {range.available ? <dl className="c-stats">
      <div><dt>近 {range.window_days} 日平均</dt><dd>{range.mean}</dd></div>
      <div><dt>標準差</dt><dd>{range.stdev}</dd></div>
      <div><dt>P10 – P90</dt><dd>{range.p10} – {range.p90}</dd></div>
      <div><dt>最低 – 最高</dt><dd>{range.min} – {range.max}</dd></div>
      {range.current_percentile_position && <div><dt>目前位置</dt>
        <dd>區間的 {range.current_percentile_position}%</dd></div>}
    </dl> : <p className="c-muted">{range.reason}</p>}
    {range.disclaimer && <p className="c-note">{range.disclaimer}</p>}
    {history.note && <p className="c-note">走勢圖：{history.note}</p>}
  </section>
}

// ---------------------------------------------------------------- 換匯計畫

function PlanView({ plan }: { plan: FxPlan }) {
  return <div className="c-plan">
    <div className="c-tiles">
      <div className="c-tile"><span>還需換匯</span><strong>{money(plan.required_amount, plan.currency)}</strong></div>
      <div className="c-tile"><span>估計台幣（區間）</span>
        <strong className="c-small">{plan.twd_estimate_low && plan.twd_estimate_high
          ? `${money(plan.twd_estimate_low)} – ${money(plan.twd_estimate_high)}` : '—'}</strong></div>
      <div className="c-tile"><span>計畫版本</span><strong className="c-small">
        {plan.stored ? `已儲存 · 款項版本 ${plan.revision}` : '即時試算（尚未儲存）'}</strong></div>
    </div>
    {plan.warnings.map((w) => w.code === 'NO_FX_NEEDED'
      ? <p key={w.code + w.message} className="c-banner c-banner-ok">{w.message}</p>
      : <p key={w.code + w.message} role="alert" className="c-banner c-banner-warn">{w.message}</p>)}
    {plan.steps.some((s) => s.bank_name) && <p className="c-note">
      外幣不跨行轉帳：每一批都在同一家銀行買、存進該行外幣帳戶，最後從同一家匯出。
      換匯銀行由付款比較決定（你選的電匯方案，或目前最便宜、你有帳戶的銀行）；估計台幣已加上該行相對牌告平均的差價。</p>}
    <div className="c-table-wrap"><table className="c-table">
      <thead><tr><th>換匯日</th><th>用途</th><th>在哪家換</th><th>金額</th><th>估計台幣</th><th>最晚安全日</th><th>提示</th></tr></thead>
      <tbody>{plan.steps.map((s) => <tr key={`${s.obligation_id}-${s.date}`} className={s.urgent ? 'c-urgent' : undefined}>
        <td>{s.date}</td><td>{s.reason}</td>
        <td>{s.bank_name ? <>{s.bank_name}<small className="c-bank-src">
          {s.bank_source === 'selected' ? '你選的方案' : '目前最便宜'}</small></> : '—'}</td>
        <td>{money(s.amount, plan.currency)}</td>
        <td>{s.twd_low && s.twd_high ? `${money(s.twd_low)} – ${money(s.twd_high)}` : '—'}</td>
        <td>{s.latest_safe_date}</td>
        <td>{s.urgent ? '已逾安全日，請立即處理'
          : s.trigger_ask ? `賣出價 ≤ ${s.trigger_ask} 可考慮提前` : ''}</td>
      </tr>)}</tbody>
    </table></div>
  </div>
}

function PlanPanel({ onSaved }: { onSaved: () => void }) {
  const [profile, setProfile] = useState<RiskProfile | null>(null)
  const [state, setState] = useState<Load<PlanData>>({ status: 'loading' })
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState<string | null>(null)

  const load = useCallback((p: RiskProfile | null) => {
    setState({ status: 'loading' })
    getPlans(p ?? undefined)
      .then((r) => setState({ status: 'ready', data: { plans: r.data, revision: r.revision } }))
      .catch((e) => setState({ status: 'error', message: errorText(e) }))
  }, [])
  useEffect(() => { load(profile) }, [load, profile])

  const stored = state.status === 'ready' && state.data.plans[0]?.stored
  const shown = profile ?? (state.status === 'ready' ? state.data.plans[0]?.risk_profile : undefined) ?? 'balanced'

  async function save() {
    if (state.status !== 'ready') return
    setBusy(true); setMessage(null)
    try {
      const r = await replan(newEventId('manual'), 'manual_refresh', state.data.revision, shown)
      setProfile(null)
      load(null)
      onSaved()
      setMessage(r.data.notifications[0]?.new_summary
        ? `已儲存：${r.data.notifications[0].new_summary}` : '已重新規劃並儲存，結果已寫入 AI 通知。')
    } catch (e) { setMessage(errorText(e)) } finally { setBusy(false) }
  }

  return <section className="c-panel">
    <div className="c-head"><h2>換匯計畫</h2><span className="c-tag">模擬試算</span></div>
    <fieldset className="c-profiles"><legend>風險偏好（只改變分批時間，總額不變）</legend>
      {riskProfiles.map((p) => <label key={p.value} className={shown === p.value ? 'c-picked' : undefined}>
        <input type="radio" name="risk" value={p.value} checked={shown === p.value}
          onChange={() => setProfile(p.value)} />
        <strong>{p.label}</strong><small>{p.hint}</small></label>)}
    </fieldset>
    {state.status === 'loading' && <p role="status">正在計算換匯計畫…</p>}
    {state.status === 'error' && <Retry message={state.message} onRetry={() => load(profile)} />}
    {state.status === 'ready' && state.data.plans.length === 0 &&
      <p className="c-muted">目前沒有需要換匯的金額：可能還沒有款項，或既有外幣已足夠。
        可先到 <Link to="/payments">繳費管理</Link> 匯入文件、到 <Link to="/funding">資金與現金流</Link> 新增帳戶。</p>}
    {state.status === 'ready' && state.data.plans.map((plan) => <PlanView key={plan.currency} plan={plan} />)}
    {state.status === 'ready' && state.data.plans.length > 0 && <div className="c-actions">
      <button type="button" disabled={busy} onClick={save}>
        {busy ? '重新規劃中…' : stored && !profile ? '重新規劃' : `以「${riskProfiles.find((p) => p.value === shown)?.label}」儲存計畫`}
      </button>
      <span className="c-muted">系統只提供建議時程，不會自動換匯或下單。</span>
    </div>}
    {message && <p role="status" className="c-note">{message}</p>}
  </section>
}

// ---------------------------------------------------------------- 示範匯率事件

function FxEventPanel({ current, onReplanned }: { current: string | undefined; onReplanned: (r: ReplanResult) => void }) {
  const [ask, setAsk] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<ReplanResult | null>(null)

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!/^\d+(\.\d{1,6})?$/.test(ask.trim())) { setError('請輸入匯率，例如 31.7'); return }
    setBusy(true); setError(null); setResult(null)
    try {
      const created = await createFxEvent(ask.trim())
      const r = await replan(created.data.event_id, 'fx_changed', created.data.revision)
      setResult(r.data); onReplanned(r.data)
    } catch (e) { setError(errorText(e)) } finally { setBusy(false) }
  }

  return <section className="c-panel">
    <div className="c-head"><h2>模擬匯率變動</h2><span className="c-tag">Demo</span></div>
    <p className="c-muted">輸入新的 USD 賣出價，Agent 會重新讀取款項與資金、重算換匯步驟與台幣估算，並產生通知。只影響你的示範工作階段。</p>
    <form className="c-form" onSubmit={submit}>
      <label>新的賣出價<input inputMode="decimal" value={ask} placeholder={current ?? '31.7'}
        onChange={(e) => setAsk(e.target.value)} /></label>
      <button disabled={busy}>{busy ? 'Agent 重新規劃中…' : '送出並重新規劃'}</button>
    </form>
    {error && <p role="alert" className="c-error-text">{error}</p>}
    {result && <ReplanSummary result={result} />}
  </section>
}

export function ReplanSummary({ result }: { result: ReplanResult }) {
  const note = result.notifications[0]
  return <div className="c-result" role="status">
    <p><strong>{note?.title ?? '已重新規劃'}</strong>{result.deduplicated && '（重複事件，沿用上次結果）'}</p>
    {note && note.changes.length > 0 && <ul className="c-changes">{note.changes.map((c) =>
      <li key={c.label}><span>{c.label}</span><span>{c.old ?? '—'} → <strong>{c.new ?? '—'}</strong></span></li>)}</ul>}
    {note && <p>{note.action}</p>}
    {result.reasoner === 'bedrock' && <p><strong>AI 說明（Bedrock）</strong> {result.explanation}</p>}
    <p className="c-muted">Agent 呼叫：{result.tool_calls.map((t) => t.name).join('、')} · <Link to="/notifications">查看通知</Link></p>
  </div>
}

// ---------------------------------------------------------------- 頁面

export function FxPage() {
  const [history, setHistory] = useState<Load<History>>({ status: 'loading' })
  const [version, setVersion] = useState(0)
  const [pending, setPending] = useState<string | null>(null)

  const loadHistory = useCallback(() => {
    setHistory({ status: 'loading' })
    getHistory().then((r) => setHistory({ status: 'ready', data: r.data }))
      .catch((e) => setHistory({ status: 'error', message: errorText(e) }))
  }, [])

  // 進頁面先處理 A 尚未處理的文件事件（主動重規劃），再載入計畫
  useEffect(() => {
    processPending().then((r) => {
      const done = r.data.filter((item) => item.status === 'completed').length
      if (done) { setPending(`已依 ${done} 份新確認的文件自動重新規劃。`); setVersion((v) => v + 1) }
    }).catch(() => undefined)
    loadHistory()
  }, [loadHistory])

  const refresh = () => { setVersion((v) => v + 1); loadHistory() }

  return <div className="c-page">
    {pending && <p role="status" className="c-banner c-banner-ok">{pending} <Link to="/notifications">查看通知</Link></p>}
    {history.status === 'loading' && <p role="status">正在載入匯率…</p>}
    {history.status === 'error' && <Retry message={history.message} onRetry={loadHistory} />}
    {history.status === 'ready' && <RatePanel history={history.data} />}
    <PlanPanel key={version} onSaved={loadHistory} />
    <FxEventPanel current={history.status === 'ready' ? history.data.current?.ask : undefined} onReplanned={refresh} />
  </div>
}
