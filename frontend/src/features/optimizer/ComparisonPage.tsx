import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  api, methodNames, money, providerName, rateToPercent,
  type BankRef, type ExistingFx, type LockedFx, type Obligation, type OptionsData, type PaymentOption, type PaymentSelection, type PlanUpdate, type ReferenceBanks,
} from '../funding/api'
import '../funding/funding.css'

type Load<T> = { status: 'loading' } | { status: 'error'; message: string } | { status: 'ready'; data: T }

const feeNames: Record<string, string> = {
  fx_value_twd: '外幣金額（換成台幣）',
  existing_fx_used: '用掉已有的外幣',
  existing_fx_value_twd: '已有外幣的價值',
  converted_twd: '這次換匯要付的台幣',
  wire_fee_twd: '電匯手續費',
  cable_fee_twd: '郵電費',
  intermediary_fee_twd: '中轉行費用（估）',
  merchant_fee_twd: '收款方刷卡手續費',
  card_overseas_fee_twd: '海外交易手續費',
  card_reward_twd: '信用卡回饋',
  platform_fee_twd: '平台手續費',
  transfer_in_twd: '跨行轉帳手續費',
  float_interest_twd: '晚扣款多領的利息',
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
  return <article className={`b-option b-option-rank-${option.rank} ${best ? 'b-option-best' : ''} ${partner ? 'b-option-partner' : ''} ${selected ? 'b-option-selected' : ''}`}>
    <div className="b-option-head">
      <div className="b-option-title">
        <span className="b-rank" aria-label={`第 ${option.rank} 名`}>{option.rank}</span>
        <div><strong>{optionTitle(option)}</strong>
          <div className="b-option-tags">
            {best && <span className="b-tag b-tag-selected">最划算</span>}
            {partner && <span className="b-tag b-tag-partner">華南客戶優惠</span>}
            {option.needs_new_account && <span className="b-tag b-tag-warn">需先開戶</span>}
          </div></div>
      </div>
      <div className="b-row-side">
        <span className="b-cost">TWD {money(option.cost_twd)}</span>
        <span className="b-cost-note">{best ? '總成本最低' : `多 TWD ${money(option.delta_vs_best_twd)}`}</span>
      </div>
    </div>
    <dl className="b-keyfacts">
      <div><dt>這次要拿出的台幣</dt><dd>TWD {money(option.new_cash_twd)}</dd></div>
      <div><dt>到帳時間</dt><dd>約 {option.arrival_business_days ?? '—'} 個營業日</dd></div>
      <div><dt>最晚付款日</dt><dd>{option.latest_send_date ?? '—'}</dd></div>
    </dl>
    {option.notes && option.notes.length > 0 && <details className="b-notes-menu">
      <summary className="b-muted">注意事項（{option.notes.length}）</summary>
      <ul className="b-notes">{option.notes.map((n) => <li key={n}>{n}</li>)}</ul></details>}
    <div className="b-option-foot">
      <details><summary className="b-muted">費用明細</summary>
        <ul className="b-breakdown">{Object.entries(option.fee_breakdown).map(([key, value]) => <li key={key}>
          <span>{feeNames[key] ?? key}</span>
          <span>{key === 'existing_fx_used' ? money(value, currency) : `TWD ${money(value)}`}</span></li>)}</ul>
      </details>
      {selected
        ? <span className="b-tag b-tag-selected">✓ 已選擇</span>
        : <button type="button" className="b-secondary" disabled={busy} onClick={() => onSelect(option)}>選這個方案</button>}
    </div>
  </article>
}

/** 「國際電匯・元大」；名稱已含方式時（第三方支付平台）不重複。 */
function optionTitle(option: PaymentOption): string {
  const method = methodNames[option.method] ?? option.method
  const provider = providerName(option.provider)
  return provider.startsWith(method) ? provider : `${method}・${provider}`
}

function ExistingFxPanel({ fx, locked, currency }: { fx?: ExistingFx | null; locked?: LockedFx[]; currency: string }) {
  if (!fx && !(locked && locked.length)) return null
  const gain = fx?.gain_vs_cost_twd ? Number(fx.gain_vs_cost_twd) : null
  return <details className="b-ref-item" aria-label="你已有的外幣">
    <summary><strong>你已有的外幣</strong></summary>
    <ul className="b-fx-list">
      {fx && <li>
        <strong>{fx.sources.map((s) => `${s.name ?? '外幣帳戶'} ${money(s.amount, currency)}`).join('、')}</strong>
        <span>從這家匯出才會先用掉</span></li>}
      {fx?.avg_cost_rate && gain !== null && <li>
        <strong>買入 {fx.avg_cost_rate} → 現值 {fx.value_rate}</strong>
        <span>帳面 {gain >= 0 ? '+' : '−'}TWD {money(String(Math.abs(gain)))}（不影響排名）</span></li>}
      {fx?.hold_vs_spend && <li>
        <strong>{currency} 活存利率 {(Number(fx.hold_vs_spend.fx_interest_rate) * 100).toFixed(2)}%、台幣 {(Number(fx.hold_vs_spend.twd_interest_rate) * 100).toFixed(2)}%</strong>
        <span>{fx.hold_vs_spend.verdict}</span></li>}
      {locked?.map((d) => <li key={d.account_id}>
        <strong>{d.name ?? '外幣定存'} {money(d.amount, currency)}・{d.maturity_date} 到期</strong>
        <span>{d.verdict ?? `提前解約約少拿 TWD ${money(d.penalty_twd)} 利息`}</span></li>)}
    </ul>
  </details>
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
  const [planUpdate, setPlanUpdate] = useState<PlanUpdate | null>(null)

  useEffect(() => {
    let alive = true
    setState({ status: 'loading' })
    api<OptionsData>(`/obligations/${obligation.id}/options`)
      .then((r) => { if (alive) { setState({ status: 'ready', data: r.data }); setRevision(r.revision) } })
      .catch((caught) => { if (alive) setState({ status: 'error', message: errorText(caught) }) })
    return () => { alive = false }
  }, [obligation.id, attempt])

  async function act(request: () => Promise<{ data: { plan_update?: PlanUpdate | null } }>) {
    setBusy(true); setActionError(''); setPlanUpdate(null)
    try { const result = await request(); setPlanUpdate(result.data.plan_update ?? null); setAttempt((n) => n + 1) }
    catch (caught) { setActionError(errorText(caught)); setAttempt((n) => n + 1) }
    finally { setBusy(false) }
  }
  const path = `/obligations/${obligation.id}/selected-option`
  type Result = { plan_update?: PlanUpdate | null }
  const select = (option: PaymentOption) => act(() => api<Result>(path, {
    method: 'PUT', body: JSON.stringify({ option_id: option.id, expected_revision: revision }) }))
  const clear = () => act(() => api<Result>(path, { method: 'DELETE' }))

  if (state.status === 'loading') return <p role="status">比較中…</p>
  if (state.status === 'error') return <div role="alert" className="b-error"><p>{state.message}</p>
    <button type="button" className="b-secondary" onClick={() => setAttempt(attempt + 1)}>重新計算</button></div>

  const { eligible_options: eligible, ineligible_options: ineligible, partner_offer: upsell, selection } = state.data
  const basisDate = eligible.find((o) => o.method === 'wire' && !o.offer_applied)?.latest_send_date
  const selectedId = selection && !selection.stale ? selection.option_id : null
  return <>
    {selection && <SelectionBanner selection={selection} onClear={clear} busy={busy} />}
    {actionError && <p role="alert" className="b-error-text">{actionError}</p>}
    {planUpdate?.status === 'updated' && <p className="b-muted" role="status">換匯計畫已依這個選擇更新，<Link to="/fx">看智慧換匯</Link>。</p>}
    {planUpdate?.status === 'failed' && <p className="b-error-text" role="status">方案已儲存，但換匯計畫暫時沒更新（{planUpdate.error_code}），可到 <Link to="/notifications">AI 通知</Link> 重新規劃。</p>}
    {eligible.length === 0
      ? <div className="b-banner b-banner-warn" role="status">目前沒有可行的付款方式，請看下方原因。</div>
      : <div className="b-options">{eligible.map((o) => <OptionCard key={o.id} option={o} currency={obligation.currency}
        selected={o.id === selectedId} busy={busy} onSelect={select} />)}</div>}
    {upsell && <PartnerUpsell offer={upsell} />}
    {(state.data.existing_fx || state.data.locked_fx?.length || ineligible.length > 0) && <section className="b-panel b-ref-panel" aria-label="參考資訊">
      <h3>參考資訊</h3>
      <ExistingFxPanel fx={state.data.existing_fx} locked={state.data.locked_fx} currency={obligation.currency} />
      {ineligible.length > 0 && <details className="b-ref-item">
        <summary><strong>目前不能用的方式</strong></summary>
        <ul className="b-ineligible">{ineligible.map((o) => <li key={o.id}>
          <strong>{methodNames[o.method] ?? o.method}{o.method === 'wire' && o.provider !== '電匯' && o.provider !== '—' ? `・${providerName(o.provider)}` : ''}</strong>
          <span>{o.reason}</span></li>)}</ul>
      </details>}
    </section>}
  </>
}

function wireText(wire: NonNullable<BankRef['wire']>) {
  const fee = wire.fee_rate === '0'
    ? (wire.fee_min_twd === '0' ? '免手續費' : `${money(wire.fee_min_twd)} 元`)
    : `${rateToPercent(wire.fee_rate)}%（${money(wire.fee_min_twd)}–${money(wire.fee_max_twd)} 元）`
  return `${fee}＋郵電費 ${money(wire.cable_fee_twd)} 元`
}

function timeText(iso: string | null | undefined) {
  if (!iso) return '尚未取得'
  const d = new Date(iso)
  return `${d.getMonth() + 1}/${d.getDate()} ${d.toLocaleTimeString('zh-TW', { hour: '2-digit', minute: '2-digit', hour12: false })}`
}

/** 各銀行牌告匯率與電匯手續費（B 的參考資料 API）。 */
function BankReferencePanel({ currency }: { currency: string }) {
  const [data, setData] = useState<ReferenceBanks | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const load = () => api<ReferenceBanks>('/reference/banks').then((r) => { setData(r.data); setError('') })
    .catch((caught) => setError(errorText(caught)))
  useEffect(() => { load() }, [])
  async function refresh() {
    setBusy(true)
    try { await api('/reference/refresh', { method: 'POST' }); await load() }
    catch (caught) { setError(errorText(caught)) } finally { setBusy(false) }
  }

  const rows = (data?.banks ?? []).filter((bank) => bank.rate_auto_update)
    .map((bank) => ({ bank, rate: bank.rates.find((r) => r.currency === currency) }))
  const sells = rows.map((r) => Number(r.rate?.spot_sell)).filter((n) => n > 0)
  const buys = rows.map((r) => Number(r.rate?.spot_buy)).filter((n) => n > 0)
  const lowestSell = sells.length ? Math.min(...sells) : null
  const highestBuy = buys.length ? Math.max(...buys) : null

  return <section className="b-panel" aria-labelledby="b-reference">
    <div className="b-panel-head">
      <h2 id="b-reference">各銀行 {currency} 匯率與電匯手續費</h2>
      <button type="button" className="b-secondary" disabled={busy} onClick={refresh}>{busy ? '更新中…' : '更新匯率'}</button>
    </div>
    {error && <p role="alert" className="b-error-text">{error}</p>}
    {!data ? !error && <p role="status">載入中…</p> : <>
      <p className="b-muted">買外幣看「賣出」，越低越好。每 {Math.round(data.rates_ttl_seconds / 60)} 分鐘自動更新，最近更新 {timeText(data.rates_fetched_at)}
        {data.rates_mode === 'off' && '（目前已關閉自動更新）'}。</p>
      <div className="b-table-wrap"><table className="b-table b-ref-table">
        <thead><tr><th>銀行</th><th>即期買入</th><th>即期賣出</th><th>電匯手續費</th></tr></thead>
        <tbody>{rows.map(({ bank, rate }) => <tr key={bank.id}>
          <th scope="row">{bank.name}</th>
          <td>{rate?.spot_buy ?? '—'}{rate && Number(rate.spot_buy) === highestBuy && <span className="b-best">最高</span>}</td>
          <td>{rate?.spot_sell ?? '—'}{rate && Number(rate.spot_sell) === lowestSell && <span className="b-best">最低</span>}</td>
          <td>{bank.wire ? wireText(bank.wire) : <small className="b-muted">無線上匯款資料</small>}</td>
        </tr>)}</tbody>
      </table></div>
      <p className="b-muted b-footnote">資料取自各銀行官網，實際以銀行為準。</p>
      {data.cards && data.cards.length > 0 && <details className="b-card-ref">
        <summary>信用卡海外刷卡參考（{data.cards.length} 張）</summary>
        <div className="b-table-wrap"><table className="b-table b-ref-table">
          <thead><tr><th>卡片</th><th>海外手續費</th><th>回饋</th><th>備註</th></tr></thead>
          <tbody>{data.cards.map((card) => <tr key={card.id}>
            <th scope="row">{card.name}</th>
            <td>{card.overseas_fee_rate ? `${rateToPercent(card.overseas_fee_rate)}%` : '—'}</td>
            <td>{card.reward_rate ? `${rateToPercent(card.reward_rate)}%` : '—'}</td>
            <td><small>{[card.online_overseas_reward === false ? '限實體店，線上繳費無回饋' : '',
              card.valid_until ? `活動到 ${card.valid_until}` : ''].filter(Boolean).join('・') || '—'}</small></td>
          </tr>)}</tbody>
        </table></div>
        <p className="b-muted b-footnote">回饋整理自公開網站。</p>
      </details>}
    </>}
  </section>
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
  if (state.data.length === 0) return <div className="b-page">
    <section className="b-panel"><p className="b-muted">目前沒有待付款項。請先到「繳費管理」匯入並確認繳費文件。</p></section>
    <BankReferencePanel currency="USD" />
  </div>

  const obligation = state.data.find((o) => o.id === selected) ?? state.data[0]
  return <div className="b-page">
    <section className="b-panel">
      <div className="b-fields">
        <label className="b-form"><span className="b-pick-label"><span aria-hidden="true">✿</span> 要比較的款項</span><select value={obligation.id} onChange={(e) => setSelected(e.target.value)}>
          {state.data.map((o) => <option key={o.id} value={o.id}>{o.name} · {money(o.net_amount, o.currency)} · 截止 {o.due_date}</option>)}
        </select></label>
      </div>
      <Options obligation={obligation} />
    </section>
    <BankReferencePanel currency={obligation.currency} />
  </div>
}
