import { useCallback, useEffect, useState, type FormEvent, type MouseEvent as ReactMouseEvent } from 'react'
import { Link } from 'react-router-dom'
import {
  createFxEvent, errorText, getForecast, getHistory, getPlans, localTime, money, newEventId, processPending, replan,
  riskProfiles, type Forecast, type ForecastPoint, type FxPlan, type History, type Rate, type ReplanResult, type RiskProfile,
} from './api'
import './fx.css'

type Load<T> = { status: 'loading' } | { status: 'error'; message: string } | { status: 'ready'; data: T }
type PlanData = { plans: FxPlan[]; revision: number }

function Retry({ message, onRetry }: { message: string; onRetry: () => void }) {
  return <div role="alert" className="c-error"><p>{message}</p>
    <button type="button" className="c-secondary" onClick={onRetry}>重新載入</button></div>
}

// ---------------------------------------------------------------- 匯率與歷史區間

const RANGES = [
  { key: '1w', label: '1 週', days: 7 },
  { key: '1m', label: '1 個月', days: 31 },
  { key: '3m', label: '3 個月', days: 92 },
  { key: '6m', label: '6 個月', days: 183 },
  { key: '1y', label: '1 年', days: 366 },
  { key: '5y', label: '5 年', days: 1827 },
] as const
type RangeKey = typeof RANGES[number]['key']

const dayMs = 86_400_000
const toTime = (d: string) => new Date(`${d}T00:00:00`).getTime()
const shortDate = (t: number, long: boolean) => {
  const d = new Date(t)
  return long ? `${d.getFullYear()}/${d.getMonth() + 1}` : `${d.getMonth() + 1}/${d.getDate()}`
}

/** 「好看」的刻度：0.05、0.1、0.2、0.5、1… */
function niceTicks(min: number, max: number, count = 5) {
  const raw = (max - min) / count
  const mag = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? raw
  const ticks: number[] = []
  for (let v = Math.ceil(min / step) * step; v <= max + 1e-9; v += step) ticks.push(Number(v.toFixed(6)))
  return { ticks, step }
}

type Pt = { t: number; date: string; ask: number; mid?: string; fc?: ForecastPoint }

/** 只用於畫圖座標；權威數字一律顯示 API 回傳的字串。 */
function Chart({ history, forecast }: { history: History; forecast: Forecast | null }) {
  const [rangeKey, setRangeKey] = useState<RangeKey>('3m')
  const [hover, setHover] = useState<number | null>(null)
  const all = history.points
  if (all.length < 2) return <p className="c-muted">沒有足夠的歷史資料可畫圖。</p>
  const lastTime = toTime(all[all.length - 1].date)
  const span = RANGES.find((r) => r.key === rangeKey)!.days
  const points = all.filter((p) => toTime(p.date) >= lastTime - span * dayMs)
  const real = history.source === 'cbc'
  const { range } = history
  const current = history.current ? Number(history.current.ask) : null
  // 預測：往後畫與所選期間一樣長（最多 1 年）
  const fcSpan = Math.min(span, 366)
  const fc = forecast?.available ? forecast.points.filter((p) => toTime(p.date) > lastTime
    && toTime(p.date) <= lastTime + fcSpan * dayMs) : []
  const series: Pt[] = [
    ...points.map((p) => ({ t: toTime(p.date), date: p.date, ask: Number(p.ask), mid: p.mid })),
    ...fc.map((p) => ({ t: toTime(p.date), date: p.date, ask: Number(p.ask), fc: p })),
  ]
  const values = [...points.map((p) => Number(p.ask)), ...fc.flatMap((p) => [Number(p.ask_low), Number(p.ask_high)]),
    ...(current !== null ? [current] : [])]
  const lo = Math.min(...values), hi = Math.max(...values)
  const padV = Math.max((hi - lo) * 0.08, 0.02)
  const { ticks: yTicks, step: yStep } = niceTicks(lo - padV, hi + padV)
  const yDigits = Math.min(3, Math.max(1, -Math.floor(Math.log10(yStep) + 1e-9)))
  const min = Math.min(lo - padV, yTicks[0]), max = Math.max(hi + padV, yTicks[yTicks.length - 1])

  const w = 720, h = 280, left = 52, right = 16, top = 14, bottom = 30
  const t0 = toTime(points[0].date)
  const t1 = Math.max(series[series.length - 1].t, t0 + dayMs)
  const x = (t: number) => left + ((t - t0) / (t1 - t0)) * (w - left - right)
  const y = (v: number) => top + (1 - (v - min) / (max - min)) * (h - top - bottom)
  const line = points.map((p, i) => `${i ? 'L' : 'M'}${x(toTime(p.date)).toFixed(1)},${y(Number(p.ask)).toFixed(1)}`).join(' ')
  const lastPt = points[points.length - 1]
  const start = `${x(lastTime).toFixed(1)},${y(Number(lastPt.ask)).toFixed(1)}`
  const fcLine = fc.length ? `M${start} ` + fc.map((p) => `L${x(toTime(p.date)).toFixed(1)},${y(Number(p.ask)).toFixed(1)}`).join(' ') : ''
  const fcBand = fc.length ? `M${start} ` + fc.map((p) => `L${x(toTime(p.date)).toFixed(1)},${y(Number(p.ask_high)).toFixed(1)}`).join(' ')
    + ' ' + [...fc].reverse().map((p) => `L${x(toTime(p.date)).toFixed(1)},${y(Number(p.ask_low)).toFixed(1)}`).join(' ') + ' Z' : ''

  const long = (t1 - t0) / dayMs > 200
  const xTickCount = 6
  const xTicks = Array.from({ length: xTickCount }, (_, i) => t0 + ((t1 - t0) * i) / (xTickCount - 1))
  const bandFrom = range.available && range.from ? Math.max(toTime(range.from), t0) : null
  const band = range.available && range.p10 && range.p90 && bandFrom !== null && bandFrom <= lastTime
    ? { x: x(bandFrom), top: y(Number(range.p90)), bottom: y(Number(range.p10)) } : null

  function onMove(event: ReactMouseEvent<SVGSVGElement>) {
    const box = event.currentTarget.getBoundingClientRect()
    const vx = ((event.clientX - box.left) / box.width) * w
    if (vx < left || vx > w - right) { setHover(null); return }
    const t = t0 + ((vx - left) / (w - left - right)) * (t1 - t0)
    let best = 0
    series.forEach((p, i) => { if (Math.abs(p.t - t) < Math.abs(series[best].t - t)) best = i })
    setHover(best)
  }
  const hp = hover !== null ? series[hover] : null
  const hx = hp ? x(hp.t) : 0
  const tipW = 150, tipX = hp ? Math.min(Math.max(hx + 8, left), w - right - tipW) : 0
  const flip = hp && hx + 8 + tipW > w - right
  const label = real ? '銀行賣出價估計（央行收盤價＋價差）' : '賣出價（合成示範資料）'

  return <figure className="c-chart">
    <div className="c-range" role="group" aria-label="走勢圖期間">
      {RANGES.map((r) => <button key={r.key} type="button" aria-pressed={r.key === rangeKey}
        className={r.key === rangeKey ? 'c-range-on' : ''} onClick={() => { setRangeKey(r.key); setHover(null) }}>
        {r.label}</button>)}
    </div>
    <svg viewBox={`0 0 ${w} ${h}`} role="img" onMouseMove={onMove} onMouseLeave={() => setHover(null)}
      aria-label={`${history.currency}/TWD 每日走勢，${points[0].date} 到 ${series[series.length - 1].date}`}>
      {yTicks.map((v) => <g key={v}>
        <line x1={left} x2={w - right} y1={y(v)} y2={y(v)} className="c-grid" />
        <text x={left - 6} y={y(v) + 4} className="c-axis-text" textAnchor="end">{v.toFixed(yDigits)}</text>
      </g>)}
      {xTicks.map((t, i) => <text key={t} x={x(t)} y={h - 10} className="c-axis-text"
        textAnchor={i === 0 ? 'start' : i === xTickCount - 1 ? 'end' : 'middle'}>{shortDate(t, long)}</text>)}
      <line x1={left} x2={left} y1={top} y2={h - bottom} className="c-axis" />
      <line x1={left} x2={w - right} y1={h - bottom} y2={h - bottom} className="c-axis" />
      {band && <rect x={band.x} y={band.top} width={Math.max(1, x(lastTime) - band.x)}
        height={Math.max(1, band.bottom - band.top)} className="c-band" />}
      {fc.length > 0 && <>
        <path d={fcBand} className="c-fc-band" />
        <line x1={x(lastTime)} x2={x(lastTime)} y1={top} y2={h - bottom} className="c-fc-divider" />
        <text x={x(lastTime) + 4} y={top + 10} className="c-axis-text">預測 →</text>
        <path d={fcLine} className="c-fc-line" />
      </>}
      <path d={line} className="c-line" />
      {current !== null && current >= min && current <= max && <>
        <line x1={left} x2={w - right} y1={y(current)} y2={y(current)} className="c-current" />
        <text x={w - right} y={y(current) - 5} className="c-axis-text c-current-text" textAnchor="end">
          目前 {history.current?.ask}</text>
      </>}
      {hp && <g className="c-hover">
        <line x1={hx} x2={hx} y1={top} y2={h - bottom} className="c-hover-line" />
        <circle cx={hx} cy={y(hp.ask)} r={4} className={hp.fc ? 'c-hover-dot c-hover-fc' : 'c-hover-dot'} />
        <g transform={`translate(${flip ? hx - 8 - tipW : tipX},${top + 4})`}>
          <rect width={tipW} height={hp.fc || hp.mid ? 52 : 38} rx={5} className="c-tip" />
          <text x={9} y={16} className="c-tip-date">{hp.date}{hp.fc ? '（預測）' : ''}</text>
          <text x={9} y={32} className="c-tip-value">{hp.fc ? '中心' : '賣出'} {hp.ask.toFixed(3)}</text>
          {hp.fc && <text x={9} y={46} className="c-tip-sub">50% 區間 {Number(hp.fc.ask_low).toFixed(3)}–{Number(hp.fc.ask_high).toFixed(3)}</text>}
          {!hp.fc && hp.mid && <text x={9} y={46} className="c-tip-sub">央行收盤 {Number(hp.mid).toFixed(3)}</text>}
        </g>
      </g>}
    </svg>
    <figcaption>
      <span><i className="c-key c-key-line" />{label}</span>
      {band && <span><i className="c-key c-key-band" />近 {range.window_days} 營業日 P10–P90</span>}
      {fc.length > 0 && <span><i className="c-key c-key-fc" />預測中心與 50% 區間</span>}
      {current !== null && <span><i className="c-key c-key-current" />目前報價（各行牌告平均）</span>}
      <span>{points[0].date} – {series[series.length - 1].date}</span>
    </figcaption>
  </figure>
}

const shortSource = (name: string) => name.startsWith('玉山') ? '玉山' : name.startsWith('ING') ? 'ING' : name.startsWith('MUFG') ? 'MUFG' : name.startsWith('中央銀行') ? '央行波動' : name

const HORIZONS = [
  { label: '1 個月後', index: 21 }, { label: '3 個月後', index: 63 },
  { label: '6 個月後', index: 126 }, { label: '1 年後', index: 252 },
]

function ForecastPanel({ forecast }: { forecast: Forecast }) {
  if (!forecast.available) return <p className="c-note">預測區間：{forecast.reason}</p>
  const pts = forecast.points
  const esunToday = forecast.base?.source === 'esun' ? pts[0] : null
  const offset = esunToday ? 0 : -1
  const rows = HORIZONS.map((hz) => ({ ...hz, p: pts[hz.index + offset] })).filter((r) => r.p)
  return <div className="c-forecast">
    <h3>匯率預測區間</h3>
    <dl className="c-stats">
      {esunToday && <div><dt>今天（玉山預測）</dt><dd>{esunToday.ask_low} – {esunToday.ask_high}</dd></div>}
      {rows.map((r) => <div key={r.label}><dt>{r.label}（{r.p.date}）</dt>
        <dd>{r.p.ask}<small className="c-fc-range"> {r.p.ask_low} – {r.p.ask_high}</small></dd></div>)}
    </dl>
  </div>
}

function rateSource(rate: Rate): string {
  if (rate.source === 'demo_event') return '示範匯率事件（模擬）'
  if (rate.source === 'bank_board_average') return `${rate.provider}（計算基準）`
  return '示範匯率（離線，非真實報價）'
}

function RatePanel({ history, forecast }: { history: History; forecast: Forecast | null }) {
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
    <Chart history={history} forecast={forecast} />
    {range.available ? <details className="c-more">
      <summary>近 {range.window_days} 日統計</summary>
      <dl className="c-stats">
      <div><dt>近 {range.window_days} 日平均</dt><dd>{range.mean}</dd></div>
      <div><dt>標準差</dt><dd>{range.stdev}</dd></div>
      <div><dt>P10 – P90</dt><dd>{range.p10} – {range.p90}</dd></div>
      <div><dt>最低 – 最高</dt><dd>{range.min} – {range.max}</dd></div>
      {range.current_percentile_position && <div><dt>目前位置</dt>
        <dd>區間的 {Math.round(Number(range.current_percentile_position))}%</dd></div>}
      </dl>
    </details> : <p className="c-muted">{range.reason}</p>}
    {forecast && <ForecastPanel forecast={forecast} />}
    {/* 資料來源收進下拉選單：預測區間的來源與走勢圖的來源 */}
    <details className="c-more">
      <summary>資料來源</summary>
      {forecast?.available && forecast.sources && forecast.sources.length > 0 && <p className="c-note">預測：{forecast.sources.map((src, i) => <span key={src.name}>{i ? '・' : ''}
        <a href={src.url} target="_blank" rel="noreferrer" title={src.detail}>{shortSource(src.name)}</a>（{src.published.slice(5)}）</span>)}</p>}
      {history.source === 'cbc'
        ? <p className="c-note">走勢圖：央行收盤＋半價差，至 {history.data_until}{history.source_url && <> · <a href={history.source_url} target="_blank" rel="noreferrer">來源</a></>}</p>
        : history.note && <p className="c-note">走勢圖：{history.note}</p>}
    </details>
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
    <p className="c-muted">輸入新賣出價，Agent 會重新規劃（僅示範）。</p>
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

  const [forecast, setForecast] = useState<Forecast | null>(null)

  const loadHistory = useCallback(() => {
    setHistory({ status: 'loading' })
    getForecast().then((r) => setForecast(r.data)).catch(() => setForecast(null))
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
    {history.status === 'ready' && <RatePanel history={history.data} forecast={forecast} />}
    <PlanPanel key={version} onSaved={loadHistory} />
    <FxEventPanel current={history.status === 'ready' ? history.data.current?.ask : undefined} onReplanned={refresh} />
  </div>
}
