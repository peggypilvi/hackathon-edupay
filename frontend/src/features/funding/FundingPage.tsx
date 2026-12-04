import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { AccountForm } from './AccountForm'
import {
  accountTypeNames, api, isPositive, localDate, money, rateToPercent,
  type Account, type AllocationData, type BankRef, type Cashflow, type CardRef, type FundingSummary,
  type Obligation, type PlanUpdate, type ReferenceBanks, type Transaction,
} from './api'
import './funding.css'

type Load<T> = { status: 'loading' } | { status: 'error'; message: string } | { status: 'ready'; data: T }

const MOCK_BANKS = [
  { code: 'HNCB', name: '華南銀行', label: '華南（存款、定存、信用卡）' },
  { code: 'MOCK_BANK_A', name: '元大銀行', label: '元大（台幣＋美元）' },
  { code: 'MOCK_BANK_B', name: '玉山銀行', label: '玉山（台幣＋信用卡）' },
]
const bankLabel = (code: string) => MOCK_BANKS.find((b) => b.code === code)?.name ?? code

function errorText(caught: unknown) {
  return caught instanceof Error ? caught.message : '發生未預期的錯誤。'
}

type Changed = (update?: PlanUpdate) => void

/** 帳戶變更會送 funding_changed 給 C；顯示換匯計畫有沒有跟著更新。 */
function PlanUpdateBanner({ update, onClose }: { update: PlanUpdate; onClose: () => void }) {
  if (update.status === 'skipped') return null
  return <div className={`b-banner ${update.status === 'updated' ? 'b-banner-ok' : 'b-banner-warn'}`} role="status">
    {update.status === 'updated'
      ? <>資金已更新，換匯計畫與通知已依新資金重新規劃。<Link to="/notifications">查看 AI 通知</Link></>
      : <>帳戶已儲存，但換匯計畫暫時沒有更新（{update.error_code}）。下方現金流仍可參考，可到 <Link to="/notifications">AI 通知</Link> 重新規劃。</>}
    {' '}<button type="button" className="b-link" onClick={onClose}>關閉</button>
  </div>
}

function Retry({ message, onRetry }: { message: string; onRetry: () => void }) {
  return <div role="alert" className="b-error"><p>{message}</p>
    <button type="button" className="b-secondary" onClick={onRetry}>重新載入</button></div>
}

// ---------------------------------------------------------------- 可用資金與帳戶

function SummaryTiles({ summary }: { summary: FundingSummary }) {
  const balances = Object.entries(summary.balances_by_currency)
  const locked = summary.locked_deposits ?? []
  const reserved = Object.entries(summary.reserved_by_currency ?? {})
  const hasOthers = summary.credit_limits.length + locked.length + reserved.length > 0
  return <div className="b-funds">
    <div className="b-funds-group">
      <h3 className="b-funds-label">可用存款</h3>
      <div className="b-funds-tiles">
        {balances.length === 0 && <p className="b-muted">還沒有可用存款。新增手動帳戶或連結模擬銀行。</p>}
        {balances.map(([currency, amount], index) => <div className={`b-fund b-tone-${index % 4}`} key={currency}>
          <span className="b-fund-cur">{currency}</span><strong>{money(amount)}</strong></div>)}
      </div>
    </div>
    {hasOthers && <div className="b-funds-group">
      <h3 className="b-funds-label">不計入可用資金</h3>
      <div className="b-funds-tiles">
        {summary.credit_limits.map((card) => <div className="b-other" key={card.account_id}>
          <span className="b-other-head">信用卡可用額度<em>不算資產</em></span>
          <strong>{money(card.available_amount, card.currency)}</strong></div>)}
        {locked.map((d) => <div className="b-other" key={d.account_id}>
          <span className="b-other-head">定存 {d.maturity_date} 到期<em>尚不可用</em></span>
          <strong>{money(d.amount, d.currency)}</strong></div>)}
        {reserved.map(([currency, amount]) => <div className="b-other" key={`r-${currency}`}>
          <span className="b-other-head">{currency} 保留不動用<em>保留</em></span>
          <strong>{money(amount, currency)}</strong></div>)}
      </div>
    </div>}
  </div>
}

const STALE_DAYS = 30

function accountDetails(account: Account, cards: CardRef[]): string[] {
  const out: string[] = []
  if (account.type === 'credit_card') {
    const card = cards.find((c) => c.id === account.card_product_id)
    if (card) out.push(card.name)
    if (account.card_fee_rate) out.push(`海外手續費 ${rateToPercent(account.card_fee_rate)}%`)
    out.push(account.card_reward_rate ? `回饋 ${rateToPercent(account.card_reward_rate)}%` : '回饋未設定')
    if (account.statement_day && account.payment_due_day) out.push(`每月 ${account.statement_day} 日結帳、${account.payment_due_day} 日繳款`)
    if (account.foreign_txn_enabled === true) out.push('國外交易已開啟')
    if (account.foreign_txn_enabled === false) out.push('國外交易未開啟（不列入付款比較）')
  }
  if (account.type === 'savings') {
    if (account.start_date || account.maturity_date) out.push(`${account.start_date ?? '?'} 起存 → ${account.maturity_date ?? '未填到期日'}`)
    if (account.interest_rate) out.push(`年利率 ${rateToPercent(account.interest_rate)}%`)
    if (account.auto_renew) out.push('到期自動續存')
  }
  if (isPositive(account.reserved_amount)) out.push(`保留 ${money(account.reserved_amount, account.currency)} 不動用`)
  if (account.avg_cost_rate) out.push(`平均買入匯率 ${account.avg_cost_rate}`)
  return out
}

/** 華南模擬 API 的交易明細：展開時才讀取。 */
function Transactions({ account }: { account: Account }) {
  const [items, setItems] = useState<Transaction[] | null>(null)
  const [error, setError] = useState('')
  function load(open: boolean) {
    if (!open || items) return
    api<{ transactions: Transaction[] }>(`/accounts/${account.id}/transactions`)
      .then((r) => setItems(r.data.transactions)).catch((caught) => setError(errorText(caught)))
  }
  return <details onToggle={(e) => load((e.target as HTMLDetailsElement).open)}>
    <summary className="b-muted">交易明細（華南模擬 API）</summary>
    {error && <p role="alert" className="b-error-text">{error}</p>}
    {!items ? !error && <p role="status" className="b-muted">載入中…</p>
      : <ul className="b-tx">{items.map((t, i) => <li key={`${t.date}-${i}`}>
          <span>{t.date} {t.description}</span><span>{money(t.amount, t.currency)}</span></li>)}</ul>}
  </details>
}

function AccountRow({ account, cards, onDelete, onEdit, busy }: {
  account: Account; cards: CardRef[]; onDelete: (a: Account) => void; onEdit: (a: Account) => void; busy: boolean
}) {
  const inactive = account.status !== 'active'
  const ageDays = account.as_of ? (Date.now() - new Date(account.as_of).getTime()) / 86_400_000 : 0
  return <li className={inactive ? 'b-inactive' : undefined}>
    <div className="b-row-main">
      <strong>{account.nickname || account.bank_code}</strong>
      {inactive && <span className="b-tag b-tag-warn">授權{account.status === 'revoked' ? '已撤銷' : '已過期'}，不計入資金</span>}
      {account.source === 'manual' && ageDays > STALE_DAYS && <span className="b-tag b-tag-warn">餘額超過 {STALE_DAYS} 天未更新，請確認</span>}
      {account.source === 'mock' && account.bank_code === 'HNCB' && <Transactions account={account} />}
    </div>
    <div className="b-row-side">
      <strong>{money(account.type === 'credit_card' ? account.available_amount : account.balance, account.currency)}</strong>
      {account.type === 'credit_card' && <span>可用額度</span>}
      {account.source === 'manual' && <span className="b-actions">
        <button type="button" className="b-link" disabled={busy} onClick={() => onEdit(account)}>編輯</button>
        <button type="button" className="b-link" disabled={busy} onClick={() => onDelete(account)}>刪除</button>
      </span>}
    </div>
  </li>
}

function MockConnect({ summary, onChanged }: { summary: FundingSummary; onChanged: Changed }) {
  const bank = 'HNCB'  // 只開放華南：其他銀行的 API 無法假設拿得到
  const [consent, setConsent] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [profile, setProfile] = useState<HuananProfile | null>(null)

  async function run(action: () => Promise<{ data: { plan_update?: PlanUpdate } }>) {
    setBusy(true); setError('')
    try { const result = await action(); onChanged(result.data.plan_update) }
    catch (caught) { setError(errorText(caught)) } finally { setBusy(false) }
  }

  return <div className="b-form">
    <p className="b-muted">合成資料，免密碼，授權 90 天。</p>
    <ul className="b-list b-connections">
      {summary.connections.length === 0 && <li className="b-muted">尚未連結任何模擬銀行。</li>}
      {summary.connections.map((c) => <li key={c.id}>
        <div className="b-row-main"><strong>{bankLabel(c.bank_code)}</strong>
          <span>{c.status === 'active' ? `授權有效至 ${localDate(c.expires_at)}` : c.status === 'revoked' ? '已撤銷' : '已過期'}
            {c.last_synced_at && ` · 同步於 ${localDate(c.last_synced_at)}`}</span></div>
        {c.status === 'active'
          ? <button type="button" className="b-secondary b-nowrap" disabled={busy}
              onClick={() => run(() => api(`/connections/${c.id}`, { method: 'DELETE' }))}>撤銷授權</button>
          : <span className="b-tag b-tag-warn">不計入資金</span>}
      </li>)}
    </ul>
    <label className="b-check"><input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
      我同意 EduPay 讀取模擬華南帳戶的帳戶與餘額（唯讀）</label>
    {error && <p role="alert" className="b-error-text">{error}</p>}
    <button type="button" disabled={!consent || busy} onClick={() => run(async () => {
      const result = await api<{ plan_update?: PlanUpdate; profile?: HuananProfile | null }>('/connections/mock',
        { method: 'POST', body: JSON.stringify({ bank_code: bank, consent: true }) })
      setConsent(false)
      setProfile(result.data.profile ?? null)
      return result
    })}>{busy ? '處理中…' : '連結（或重新授權）'}</button>
    {profile && <div className="b-profile" role="status">
      <strong>已從{profile.provider}取得：</strong>
      <ul>{profile.items.map((item) => <li key={item}>{item}</li>)}</ul>
      <p className="b-muted">{profile.note}</p>
    </div>}
  </div>
}

type HuananProfile = { provider: string; scopes: string[]; items: string[]; note: string; is_mock: boolean }

// ---------------------------------------------------------------- 資金分配與缺口

function AllocationPanel({ accounts }: { accounts: Account[] }) {
  const usable = useMemo(() => accounts.filter((a) => a.type !== 'credit_card' && a.status === 'active'
    && isPositive(a.available_amount) && a.currency !== 'TWD'), [accounts])
  const [selected, setSelected] = useState<string[] | null>(null)
  const [state, setState] = useState<Load<{ allocation: AllocationData; obligations: Obligation[] }>>({ status: 'loading' })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let alive = true
    setState({ status: 'loading' })
    Promise.all([
      api<AllocationData>('/funding/allocate', { method: 'POST', body: JSON.stringify(
        selected === null ? {} : { selected_account_ids: [...selected, ...accounts.filter((a) => a.currency === 'TWD').map((a) => a.id)] }) }),
      api<Obligation[]>('/obligations'),
    ]).then(([allocation, obligations]) => {
      if (alive) setState({ status: 'ready', data: { allocation: allocation.data, obligations: obligations.data } })
    }).catch((caught) => { if (alive) setState({ status: 'error', message: errorText(caught) }) })
    return () => { alive = false }
  }, [selected, attempt, accounts])  // summary 重新載入時 accounts 會換新，一併重算

  const accountName = (id: string) => {
    const a = accounts.find((x) => x.id === id)
    return a ? `${a.nickname || a.bank_code} ${a.currency}` : id
  }
  const toggle = (id: string) => {
    const current = selected ?? usable.map((a) => a.id)
    setSelected(current.includes(id) ? current.filter((x) => x !== id) : [...current, id])
  }

  return <section className="b-panel" aria-labelledby="b-allocation">
    <h2 id="b-allocation">既有外幣分配與待換金額</h2>
    <p className="b-muted">依截止日先後分配，同一筆錢不重複使用。</p>
    {usable.length > 0 && <fieldset className="b-choose"><legend>要動用的外幣帳戶</legend>
      {usable.map((a) => <label className="b-check" key={a.id}>
        <input type="checkbox" checked={selected === null || selected.includes(a.id)} onChange={() => toggle(a.id)} />
        {accountName(a.id)} · {money(a.available_amount)}</label>)}
    </fieldset>}
    {state.status === 'loading' && <p role="status">計算中…</p>}
    {state.status === 'error' && <Retry message={state.message} onRetry={() => setAttempt(attempt + 1)} />}
    {state.status === 'ready' && (state.data.obligations.length === 0
      ? <p className="b-muted">還沒有已確認的款項。請先到「繳費管理」匯入並確認繳費文件。</p>
      : <ul className="b-list">{state.data.obligations.filter((o) => o.status !== 'sent' && o.status !== 'received').map((o) => {
          const { allocation } = state.data
          const used = allocation.allocations.filter((a) => a.obligation_id === o.id)
          const gap = allocation.gaps.find((g) => g.obligation_id === o.id)
          return <li key={o.id}>
            <div className="b-row-main"><strong>{o.name}</strong>
              <span>截止 {o.due_date} · 應繳淨額 {money(allocation.net_amounts[o.id] ?? o.net_amount, o.currency)}</span>
              {used.map((a) => <span key={a.account_id}>用 {accountName(a.account_id)} 支付 {money(a.amount, a.currency)}</span>)}
            </div>
            <div className="b-row-side">
              {gap ? <><span>待換</span><strong className="b-gap">{money(gap.amount, gap.currency)}</strong></>
                : <><span>已備足</span><strong className="b-ok">✓</strong></>}
            </div>
          </li>
        })}</ul>)}
  </section>
}

// ---------------------------------------------------------------- 現金流

function CashflowPanel({ refreshKey }: { refreshKey: number }) {
  const [state, setState] = useState<Load<Cashflow>>({ status: 'loading' })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let alive = true
    setState({ status: 'loading' })
    api<Cashflow>('/cashflow?months=12')
      .then((r) => { if (alive) setState({ status: 'ready', data: r.data }) })
      .catch((caught) => { if (alive) setState({ status: 'error', message: errorText(caught) }) })
    return () => { alive = false }
  }, [refreshKey, attempt])

  return <section className="b-panel" aria-labelledby="b-cashflow">
    <h2 id="b-cashflow">未來 12 個月台幣現金流</h2>
    {state.status === 'loading' && <p role="status">計算中…</p>}
    {state.status === 'error' && <Retry message={state.message} onRetry={() => setAttempt(attempt + 1)} />}
    {state.status === 'ready' && <CashflowBody flow={state.data} />}
  </section>
}

function CashflowBody({ flow }: { flow: Cashflow }) {
  const hasActivity = flow.months.some((m) => m.outflows.length || m.inflows.length)
  return <>
    <div className={`b-banner ${flow.feasible ? 'b-banner-ok' : 'b-banner-warn'}`} role="status">
      {flow.feasible
        ? <>以保守估計（支出用匯率上限、只算已確認收入），台幣資金足以支應未來 12 個月。期初台幣 {money(flow.opening_balance_twd)}。</>
        : <>保守估計下，{flow.gaps[0].month} 起出現資金缺口，最多短少 TWD {money(
            flow.gaps.reduce((max, g) => (Number(g.shortfall_twd) > Number(max) ? g.shortfall_twd : max), '0'))}。</>}
    </div>
    {!hasActivity ? <p className="b-muted">這 12 個月內沒有款項或收入。</p> :
      <div className="b-table-wrap"><table className="b-table">
        <thead><tr><th>月份</th><th>支出（台幣區間）</th><th>已確認收入</th><th>月底餘額</th><th>含預期收入</th></tr></thead>
        <tbody>{flow.months.map((m) => <tr key={m.month} className={isPositive(m.shortfall_twd) ? 'b-short' : undefined}>
          <th scope="row">{m.month}</th>
          <td>{isPositive(m.outflow_twd_high) ? <>
            {m.outflow_twd_low === m.outflow_twd_high ? money(m.outflow_twd_high) : `${money(m.outflow_twd_low)} – ${money(m.outflow_twd_high)}`}
            {m.outflows.map((o, i) => <small key={i}>{o.source === 'fx_step' ? '換匯' : (o.method === 'card' ? '信用卡還款' : '電匯')} {money(o.amount, o.currency)}{o.date && ` · ${o.date}`}</small>)}
          </> : '—'}</td>
          <td>{isPositive(m.inflow_twd_confirmed) ? money(m.inflow_twd_confirmed) : '—'}
            {isPositive(m.inflow_twd_expected) && <small>另有預期 {money(m.inflow_twd_expected)}</small>}</td>
          <td className={m.end_balance_twd.startsWith('-') ? 'b-neg' : undefined}>{money(m.end_balance_twd)}</td>
          <td>{money(m.end_balance_twd_with_expected)}</td>
        </tr>)}</tbody>
      </table></div>}
    {flow.unscheduled_incomes.length > 0 && <p className="b-muted">
      尚未填入帳日期、未計入任何月份的收入：{flow.unscheduled_incomes.map((i) => `${i.name}（${money(i.amount, i.currency)}）`).join('、')}</p>}
    {flow.beyond_window.length > 0 && <p className="b-muted">超出 12 個月的項目 {flow.beyond_window.length} 筆，未列入表格。</p>}
    {flow.fx_plan?.used && <p className="b-muted">「換匯」列來自 <Link to="/fx">智慧換匯</Link> 已儲存的計畫，台幣在各換匯日付出。</p>}
    {flow.fx_plan?.stale && <div className="b-banner b-banner-warn" role="status">
      換匯計畫是依舊的款項資料排的，暫以匯出月一次換匯估算。請到 <Link to="/notifications">AI 通知</Link> 重新規劃。</div>}
    <details className="b-assumptions"><summary>計算假設</summary>
      <ul>{flow.assumptions.map((a) => <li key={a}>{a}</li>)}</ul>
      {flow.rates && flow.rates.length > 0 && <p>匯率（模擬）：{flow.rates.map((r) =>
        `${r.currency}/TWD 賣出 ${r.ask}${r.source === 'demo_event' ? '（示範匯率事件）' : ''} · ${localDate(r.as_of)}`).join('；')}。
        台幣區間依換匯模組的合成歷史波動，不是預測。</p>}</details>
  </>
}

// ---------------------------------------------------------------- Page

export function FundingPage() {
  const [state, setState] = useState<Load<FundingSummary>>({ status: 'loading' })
  const [refreshKey, setRefreshKey] = useState(0)
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState('')
  const [planUpdate, setPlanUpdate] = useState<PlanUpdate | null>(null)
  const [reference, setReference] = useState<{ banks: BankRef[]; cards: CardRef[] }>({ banks: [], cards: [] })
  const [editing, setEditing] = useState<Account | null>(null)

  useEffect(() => {
    Promise.all([api<ReferenceBanks>('/reference/banks'), api<CardRef[]>('/reference/cards')])
      .then(([b, c]) => setReference({ banks: b.data.banks, cards: c.data }))
      .catch(() => setReference({ banks: [], cards: [] }))  // 參考資料失敗時仍可自行輸入
  }, [])

  const load = useCallback(() => {
    api<FundingSummary>('/funding/summary')
      .then((r) => setState({ status: 'ready', data: r.data }))
      .catch((caught) => setState({ status: 'error', message: errorText(caught) }))
  }, [])

  useEffect(() => { load() }, [load, refreshKey])
  const refresh = () => setRefreshKey((k) => k + 1)
  const changed: Changed = (update) => { setPlanUpdate(update ?? null); setEditing(null); refresh() }

  async function remove(account: Account) {
    if (!window.confirm(`刪除「${account.nickname || account.bank_code}」這個手動帳戶？`)) return
    setBusy(true); setActionError('')
    try {
      const removed = await api<{ plan_update?: PlanUpdate }>(`/accounts/${account.id}`, { method: 'DELETE' })
      changed(removed.data.plan_update)
    }
    catch (caught) { setActionError(errorText(caught)) } finally { setBusy(false) }
  }

  if (state.status === 'loading') return <p role="status">正在載入資金資料…</p>
  if (state.status === 'error') return <Retry message={state.message} onRetry={() => { setState({ status: 'loading' }); refresh() }} />
  const summary = state.data

  return <div className="b-page">
    {planUpdate && <PlanUpdateBanner update={planUpdate} onClose={() => setPlanUpdate(null)} />}
    <section className="b-panel" aria-labelledby="b-funds">
      <h2 id="b-funds">總可用資金</h2>
      <SummaryTiles summary={summary} />
    </section>

    <div className="b-columns b-columns-main">
      <section className="b-panel" aria-labelledby="b-accounts">
        <h2 id="b-accounts">帳戶</h2>
        {actionError && <p role="alert" className="b-error-text">{actionError}</p>}
        {summary.accounts.length === 0 ? <p className="b-muted">尚無帳戶。</p>
          : <ul className="b-list">{summary.accounts.map((a) => <AccountRow key={a.id} account={a} cards={reference.cards}
              onDelete={remove} onEdit={setEditing} busy={busy} />)}</ul>}
        {editing
          ? <AccountForm key={editing.id} banks={reference.banks} cards={reference.cards} account={editing}
              onSaved={changed} onCancel={() => setEditing(null)} />
          : <AccountForm key={`new-${reference.banks.length}`} banks={reference.banks} cards={reference.cards} onSaved={changed} />}
      </section>
      <section className="b-panel" aria-labelledby="b-open-finance">
        <h2 id="b-open-finance">連結華南帳戶（模擬）</h2>
        <MockConnect summary={summary} onChanged={changed} />
      </section>
    </div>

    <AllocationPanel accounts={summary.accounts} />
    <CashflowPanel refreshKey={refreshKey} />
  </div>
}
