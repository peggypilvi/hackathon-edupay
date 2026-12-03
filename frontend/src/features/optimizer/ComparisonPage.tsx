import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  api, localDate, methodNames, money, providerName, rateToPercent, verificationNames,
  type BankRef, type ExistingFx, type LockedFx, type Obligation, type OptionsData, type PaymentOption, type PaymentSelection, type ReferenceBanks,
} from '../funding/api'
import '../funding/funding.css'

type Load<T> = { status: 'loading' } | { status: 'error'; message: string } | { status: 'ready'; data: T }

const feeNames: Record<string, string> = {
  fx_value_twd: '外幣價值（含既有外幣估值）',
  existing_fx_used: '使用既有外幣',
  existing_fx_value_twd: '既有外幣的價值（各方案相同）',
  converted_twd: '這次換匯的台幣',
  wire_fee_twd: '電匯手續費',
  cable_fee_twd: '郵電費',
  intermediary_fee_twd: '中轉行費用（估）',
  merchant_fee_twd: '收款方刷卡手續費',
  card_overseas_fee_twd: '海外交易手續費',
  card_reward_twd: '信用卡回饋',
  platform_fee_twd: '平台手續費',
  transfer_in_twd: '跨行轉入台幣手續費',
  float_interest_twd: '延後扣款多領的活存利息',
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
        {partner && <span className="b-tag b-tag-partner">華南客戶專屬優惠</span>}
        {option.needs_new_account && <span className="b-tag b-tag-warn">需先開戶</span>}</div>
      <div className="b-row-side">
        <span className="b-cost">TWD {money(option.cost_twd)}</span>
        <span>{best ? '總成本最低' : `比最低多 TWD ${money(option.delta_vs_best_twd)}`}</span>
      </div>
    </div>
    <div className="b-facts">
      <span>需新增台幣支出 TWD {money(option.new_cash_twd)}</span>
      <span>到帳約 {option.arrival_business_days ?? '—'} 個營業日</span>
      <span>最晚 {option.latest_send_date ?? '—'} 付出</span>
      {!option.is_mock && option.method === 'wire' && option.as_of &&
        <span>匯率：{providerName(option.provider)} 官網牌告即期賣出（掛牌 {option.as_of}）</span>}
      {option.method !== 'wire' && option.rate_source && <span>匯率：{option.rate_source}</span>}
    </div>
    {option.notes && option.notes.length > 0 && <ul className="b-notes">
      {option.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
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

function ExistingFxPanel({ fx, locked, currency }: { fx?: ExistingFx | null; locked?: LockedFx[]; currency: string }) {
  if (!fx && !(locked && locked.length)) return null
  return <aside className="b-panel b-fx-panel" aria-label="既有外幣怎麼算">
    <h3>既有外幣怎麼算</h3>
    {fx && <>
      <p>從持有外幣的銀行匯出時，會先用你已有的 {money(fx.amount, currency)}
        （{fx.sources.map((s) => `${s.name ?? '外幣帳戶'} ${money(s.amount, currency)}`).join('、')}），
        只有不足的部分才需要換匯。從其他銀行匯出則全額用台幣換匯，外幣保留不動（外幣跨行轉帳實務上麻煩，不考慮）。</p>
      <p>所有方案都把這筆外幣算成每 1 {currency} = TWD {fx.value_rate ?? '—'}：{fx.basis_source}。
        這樣比較的是「付款方式」本身的差別，不會因為從哪家銀行匯出而讓既有外幣變貴。</p>
      {fx.avg_cost_rate && <p className="b-muted">你當初的平均買入匯率是 {fx.avg_cost_rate}，
        以現在的價值計算{Number(fx.gain_vs_cost_twd) >= 0 ? '多賺' : '少了'}約 TWD {money(String(Math.abs(Number(fx.gain_vs_cost_twd))))}。
        當初的成本已經付出（沉沒成本），不影響哪個方式比較划算。</p>}
      {fx.hold_vs_spend && <p className="b-muted">機會成本：{currency} 活存年利率 {(Number(fx.hold_vs_spend.fx_interest_rate) * 100).toFixed(2)}%、
        台幣活存 {(Number(fx.hold_vs_spend.twd_interest_rate) * 100).toFixed(2)}%。{fx.hold_vs_spend.verdict}</p>}
    </>}
    {locked && locked.length > 0 && <>
      <h4>尚未到期的外幣定存（目前不算可用）</h4>
      <ul className="b-list">{locked.map((d) => <li key={d.account_id}>
        <div className="b-row-main"><strong>{d.name ?? '外幣定存'}</strong>
          <span>{money(d.amount, currency)}・{d.maturity_date} 到期・年利率 {d.interest_rate ? `${(Number(d.interest_rate) * 100).toFixed(2)}%` : '—'}</span></div>
        <span className="b-muted">若提前解約來付這筆：已存 {d.elapsed_days} 天，依多數銀行「利息打八折」估計少拿 {money(d.penalty_fx, currency)}
          （約 TWD {money(d.penalty_twd)}），另外放棄到期前還能賺的 {money(d.forgone_interest_fx, currency)}。實際以銀行規定為準。</span>
      </li>)}</ul>
    </>}
  </aside>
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
    <ExistingFxPanel fx={state.data.existing_fx} locked={state.data.locked_fx} currency={obligation.currency} />
    {ineligible.length > 0 && <>
      <h3>不可行的方式</h3>
      <ul className="b-list">{ineligible.map((o) => <li key={o.id}>
        <div className="b-row-main"><strong>{methodNames[o.method] ?? o.method}</strong><span>{providerName(o.provider)}</span></div>
        <span className="b-tag b-tag-warn">{o.reason}</span></li>)}</ul>
    </>}
    <p className="b-muted">總成本＝動用的既有外幣價值＋這次換匯的台幣＋各項費用－回饋，以台幣計，依此排名；「新增台幣支出」扣掉了已有的外幣。
      電匯用各銀行官網即期牌告與公告收費；信用卡與第三方支付用牌告中價估算。已連結華南時，華南優惠和其他方案一樣依成本排名，不會因為是合作銀行而置頂。
      標示「模擬」的項目為示範值。</p>
  </>
}

function wireText(wire: NonNullable<BankRef['wire']>) {
  const fee = wire.fee_rate === '0'
    ? (wire.fee_min_twd === '0' ? '免手續費' : `手續費 TWD ${money(wire.fee_min_twd)}`)
    : `手續費 ${rateToPercent(wire.fee_rate)}%（${money(wire.fee_min_twd)}–${money(wire.fee_max_twd)}）`
  return `${wire.channel}：${fee}＋郵電費 TWD ${money(wire.cable_fee_twd)}`
}

/** 各銀行官網牌告與電匯收費（B 的參考資料 API）。 */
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

  return <section className="b-panel" aria-labelledby="b-reference">
    <h2 id="b-reference">各銀行牌告匯率與電匯收費（公開資料）</h2>
    {error && <p role="alert" className="b-error-text">{error}</p>}
    {!data ? !error && <p role="status">載入中…</p> : <>
      <p className="b-muted">{data.disclaimer} 匯率每 {Math.round(data.rates_ttl_seconds / 60)} 分鐘自動從銀行官網更新
        {data.rates_fetched_at ? `（最近一次 ${localDate(data.rates_fetched_at)} ${new Date(data.rates_fetched_at).toLocaleTimeString('zh-TW')}）` : '（尚未取得）'}
        {data.rates_mode === 'off' && '；目前環境已關閉自動抓取'}。收費與卡片資料整理於 {data.checked_at}。</p>
      <div className="b-table-wrap"><table className="b-table b-ref-table">
        <thead><tr><th>銀行</th><th>{currency} 即期買入／賣出</th><th>掛牌時間</th><th>電匯收費</th><th>資料來源</th></tr></thead>
        <tbody>{data.banks.filter((bank) => bank.rate_auto_update).map((bank) => {
          const rate = bank.rates.find((r) => r.currency === currency)
          return <tr key={bank.id}>
            <th scope="row">{bank.name}</th>
            <td>{rate ? `${rate.spot_buy} ／ ${rate.spot_sell}` : <small>{bank.rate_unavailable_reason ?? '無此幣別'}</small>}</td>
            <td>{rate?.board_time ?? '—'}</td>
            <td>{bank.wire ? <>{wireText(bank.wire)}<small>{bank.wire.note}</small></> : <small>{bank.wire_unavailable_reason ?? '尚未整理收費，不列入付款比較。'}</small>}</td>
            <td>{bank.wire && <span className={`b-tag ${bank.wire.verification === 'official' ? 'b-tag-selected' : 'b-tag-warn'}`}>
              {verificationNames[bank.wire.verification]}</span>}
              {bank.wire?.source_check?.status === 'changed' && <span className="b-tag b-tag-warn">來源頁已變動，待重新核對</span>}
              {bank.wire && <a href={bank.wire.source_url} target="_blank" rel="noreferrer"> 收費來源</a>}
              {bank.rate_source_url && <a href={bank.rate_source_url} target="_blank" rel="noreferrer"> 匯率頁</a>}</td>
          </tr>
        })}</tbody>
      </table></div>
      <button type="button" className="b-secondary" disabled={busy} onClick={refresh}>{busy ? '更新中…' : '立即更新匯率'}</button>
      {data.cards && data.cards.length > 0 && <>
        <h3>信用卡海外消費參考</h3>
        <p className="b-muted">{data.card_note}</p>
        <div className="b-table-wrap"><table className="b-table b-ref-table">
          <thead><tr><th>卡片</th><th>海外手續費</th><th>試算回饋</th><th>說明</th><th>來源</th></tr></thead>
          <tbody>{data.cards.map((card) => <tr key={card.id}>
            <th scope="row">{card.name}</th>
            <td>{card.overseas_fee_rate ? `${rateToPercent(card.overseas_fee_rate)}%` : '—'}</td>
            <td>{card.reward_rate ? `${rateToPercent(card.reward_rate)}%` : '以 0 計'}
              {card.online_overseas_reward === false && <small>限實體，線上繳費不計</small>}</td>
            <td><small>{card.reward_note}{card.valid_until && `（活動到 ${card.valid_until}）`}</small></td>
            <td><span className={`b-tag ${card.verification === 'official' ? 'b-tag-selected' : 'b-tag-warn'}`}>
              {verificationNames[card.verification]}</span>
              {card.source_urls.map((u, i) => <a key={u} href={u} target="_blank" rel="noreferrer"> 來源{i + 1}</a>)}</td>
          </tr>)}</tbody>
        </table></div>
      </>}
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
        <label className="b-form">要比較的款項<select value={obligation.id} onChange={(e) => setSelected(e.target.value)}>
          {state.data.map((o) => <option key={o.id} value={o.id}>{o.name} · {money(o.net_amount, o.currency)} · 截止 {o.due_date}</option>)}
        </select></label>
      </div>
      <Options obligation={obligation} />
    </section>
    <BankReferencePanel currency={obligation.currency} />
  </div>
}
