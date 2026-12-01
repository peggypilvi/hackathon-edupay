import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, methodNames, money, providerName, type Obligation, type OptionsData, type PaymentOption, type PaymentSelection } from '../funding/api'
import '../funding/funding.css'

type Load<T> = { status: 'loading' } | { status: 'error'; message: string } | { status: 'ready'; data: T }

const feeNames: Record<string, string> = {
  fx_value_twd: '外幣價值（含既有外幣估值）',
  existing_fx_used: '使用既有外幣',
  wire_fee_twd: '電匯手續費',
  cable_fee_twd: '郵電費',
  intermediary_fee_twd: '中轉行費用（估）',
  merchant_fee_twd: '收款方刷卡手續費',
  card_overseas_fee_twd: '海外交易手續費',
  card_reward_twd: '信用卡回饋',
  platform_fee_twd: '平台手續費',
}

function errorText(caught: unknown) {
  return caught instanceof Error ? caught.message : '發生未預期的錯誤。'
}

type CardProps = {
  option: PaymentOption
  currency: string
  selected: boolean
  busy: boolean
  onSelect: (option: PaymentOption) => void
}

function OptionCard({ option, currency, selected, busy, onSelect }: CardProps) {
  const best = option.rank === 1
  const partner = option.offer_applied
  return <article className={`b-option ${best ? 'b-option-best' : ''} ${partner ? 'b-option-partner' : ''} ${selected ? 'b-option-selected' : ''}`}>
    <div className="b-option-head">
      <div><strong>#{option.rank} {methodNames[option.method] ?? option.method}</strong>
        <small>{providerName(option.provider)}{option.is_mock && ' · 模擬費率'}</small>
        {partner && <span className="b-tag b-tag-partner">華南客戶專屬優惠</span>}</div>
      <div className="b-row-side">
        <span className="b-cost">TWD {money(option.cost_twd)}</span>
        <span>{best ? '總成本最低' : `比最低多 TWD ${money(option.delta_vs_best_twd)}`}</span>
      </div>
    </div>
    <div className="b-facts">
      <span>需新增台幣支出 TWD {money(option.new_cash_twd)}</span>
      <span>到帳約 {option.arrival_business_days ?? '—'} 個營業日</span>
      <span>最晚 {option.latest_send_date ?? '—'} 付出</span>
    </div>
    <details><summary className="b-muted">費用明細</summary>
      <ul className="b-breakdown">{Object.entries(option.fee_breakdown).map(([key, value]) => <li key={key}>
        <span>{feeNames[key] ?? key}</span>
        <span>{key === 'existing_fx_used' ? money(value, currency) : `TWD ${money(value)}`}</span></li>)}</ul>
    </details>
    {selected
      ? <span className="b-tag b-tag-selected">✓ 已選擇此方案</span>
      : <button type="button" className="b-secondary" disabled={busy} onClick={() => onSelect(option)}>選擇此方案</button>}
  </article>
}

function PartnerUpsell({ offer }: { offer: NonNullable<OptionsData['partner_offer']> }) {
  const { option } = offer
  return <aside className="b-upsell" aria-label="華南客戶專屬優惠">
    <div className="b-option-head">
      <div><span className="b-tag b-tag-partner">華南客戶專屬優惠</span>
        <strong>連結華南帳戶，這筆可再省 TWD {money(offer.savings_twd)}</strong>
        <small>{providerName(option.provider)} · {methodNames[option.method] ?? option.method} · 模擬報價</small></div>
      <div className="b-row-side"><span className="b-cost">TWD {money(option.cost_twd)}</span>
        <span>需新增台幣 TWD {money(option.new_cash_twd)}</span></div>
    </div>
    <p className="b-muted">上方排名只列出你現在就能用的方式。此優惠需先連結華南帳戶。</p>
    <Link className="button" to="/huanan">前往連結華南帳戶</Link>
  </aside>
}

function SelectionBanner({ selection, onClear, busy }: { selection: PaymentSelection; onClear: () => void; busy: boolean }) {
  return <div className={`b-banner ${selection.stale ? 'b-banner-warn' : 'b-banner-ok'}`} role="status">
    {selection.stale
      ? <>先前選的「{methodNames[selection.method] ?? selection.method}・{providerName(selection.provider)}」已不可用或成本已變動，請重新選擇。</>
      : <>已選擇「{methodNames[selection.method] ?? selection.method}・{providerName(selection.provider)}」：總成本 TWD {money(selection.cost_twd)}，
          最晚 {selection.latest_send_date} 付出。現金流與最晚匯出日會依此方案計算。</>}
    {' '}<button type="button" className="b-link" disabled={busy} onClick={onClear}>取消選擇</button>
  </div>
}

function Options({ obligation }: { obligation: Obligation }) {
  const [state, setState] = useState<Load<OptionsData>>({ status: 'loading' })
  const [attempt, setAttempt] = useState(0)
  const [revision, setRevision] = useState(0)
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState('')

  useEffect(() => {
    let alive = true
    setState({ status: 'loading' })
    api<OptionsData>(`/obligations/${obligation.id}/options`)
      .then((r) => { if (alive) { setState({ status: 'ready', data: r.data }); setRevision(r.revision) } })
      .catch((caught) => { if (alive) setState({ status: 'error', message: errorText(caught) }) })
    return () => { alive = false }
  }, [obligation.id, attempt])

  async function act(request: () => Promise<unknown>) {
    setBusy(true); setActionError('')
    try { await request(); setAttempt((n) => n + 1) }
    catch (caught) { setActionError(errorText(caught)); setAttempt((n) => n + 1) }
    finally { setBusy(false) }
  }
  const path = `/obligations/${obligation.id}/selected-option`
  const select = (option: PaymentOption) => act(() => api(path, {
    method: 'PUT', body: JSON.stringify({ option_id: option.id, expected_revision: revision }) }))
  const clear = () => act(() => api(path, { method: 'DELETE' }))

  if (state.status === 'loading') return <p role="status">比較中…</p>
  if (state.status === 'error') return <div role="alert" className="b-error"><p>{state.message}</p>
    <button type="button" className="b-secondary" onClick={() => setAttempt(attempt + 1)}>重新計算</button></div>

  const { eligible_options: eligible, ineligible_options: ineligible, partner_offer: upsell, selection } = state.data
  const selectedId = selection && !selection.stale ? selection.option_id : null
  return <>
    {selection && <SelectionBanner selection={selection} onClear={clear} busy={busy} />}
    {actionError && <p role="alert" className="b-error-text">{actionError}</p>}
    {eligible.length === 0
      ? <div className="b-banner b-banner-warn" role="status">目前沒有可行的付款方式，請看下方原因。</div>
      : <div className="b-options">{eligible.map((o) => <OptionCard key={o.id} option={o} currency={obligation.currency}
        selected={o.id === selectedId} busy={busy} onSelect={select} />)}</div>}
    {upsell && <PartnerUpsell offer={upsell} />}
    {ineligible.length > 0 && <>
      <h3>不可行的方式</h3>
      <ul className="b-list">{ineligible.map((o) => <li key={o.id}>
        <div className="b-row-main"><strong>{methodNames[o.method] ?? o.method}</strong><span>{providerName(o.provider)}</span></div>
        <span className="b-tag b-tag-warn">{o.reason}</span></li>)}</ul>
    </>}
    <p className="b-muted">總成本＝外幣價值＋各項費用－回饋，以台幣計，依此排名；「新增台幣支出」扣掉了已有的外幣。
      已連結華南時，華南優惠和其他方案一樣依成本排名，不會因為是合作銀行而置頂。費率與匯率目前為示範用模擬值。</p>
  </>
}

export function ComparisonPage() {
  const [state, setState] = useState<Load<Obligation[]>>({ status: 'loading' })
  const [selected, setSelected] = useState('')
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let alive = true
    api<Obligation[]>('/obligations').then((r) => {
      if (!alive) return
      const open = r.data.filter((o) => o.status !== 'sent' && o.status !== 'received')
      setState({ status: 'ready', data: open })
      setSelected((current) => current || open[0]?.id || '')
    }).catch((caught) => { if (alive) setState({ status: 'error', message: errorText(caught) }) })
    return () => { alive = false }
  }, [attempt])

  if (state.status === 'loading') return <p role="status">正在載入款項…</p>
  if (state.status === 'error') return <div role="alert" className="b-error"><p>{state.message}</p>
    <button type="button" className="b-secondary" onClick={() => { setState({ status: 'loading' }); setAttempt(attempt + 1) }}>重新載入</button></div>
  if (state.data.length === 0) return <section className="b-panel b-page"><p className="b-muted">
    目前沒有待付款項。請先到「繳費管理」匯入並確認繳費文件。</p></section>

  const obligation = state.data.find((o) => o.id === selected) ?? state.data[0]
  return <div className="b-page">
    <section className="b-panel">
      <div className="b-fields">
        <label className="b-form">要比較的款項<select value={obligation.id} onChange={(e) => setSelected(e.target.value)}>
          {state.data.map((o) => <option key={o.id} value={o.id}>{o.name} · {money(o.net_amount, o.currency)} · 截止 {o.due_date}</option>)}
        </select></label>
      </div>
      <Options obligation={obligation} />
    </section>
  </div>
}
