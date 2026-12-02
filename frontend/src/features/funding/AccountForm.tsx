import { useMemo, useState, type FormEvent } from 'react'
import {
  accountTypeNames, api, percentToRate, rateToPercent, verificationNames,
  type Account, type AccountType, type BankRef, type CardRef, type PlanUpdate,
} from './api'

const FOREIGN = ['USD', 'CAD', 'GBP', 'EUR', 'AUD', 'JPY', 'HKD', 'SGD', 'CHF', 'NZD', 'CNY']
const OTHER = '__other__'

type Props = {
  banks: BankRef[]
  cards: CardRef[]
  /** 有值就是編輯模式（只限手動帳戶） */
  account?: Account
  onSaved: (update?: PlanUpdate) => void
  onCancel?: () => void
}

type Form = {
  bankId: string
  bankName: string
  type: AccountType
  currency: string
  amount: string
  nickname: string
  reserved: string
  cardId: string
  feePct: string
  rewardPct: string
  statementDay: string
  dueDay: string
  startDate: string
  maturityDate: string
  ratePct: string
  autoRenew: boolean
  foreignTxn: '' | 'yes' | 'no'
  avgCost: string
}

function initial(account: Account | undefined, banks: BankRef[]): Form {
  if (!account) {
    return { bankId: banks[0]?.id ?? OTHER, bankName: '', type: 'deposit', currency: 'TWD', amount: '', nickname: '',
      reserved: '', cardId: '', feePct: '', rewardPct: '', statementDay: '', dueDay: '', startDate: '',
      maturityDate: '', ratePct: '', autoRenew: false, foreignTxn: '', avgCost: '' }
  }
  const known = banks.some((b) => b.id === account.bank_id)
  return {
    bankId: known ? account.bank_id! : OTHER,
    bankName: account.bank_code,
    type: account.type,
    currency: account.currency,
    amount: account.type === 'credit_card' ? account.available_amount : account.balance,
    nickname: account.nickname ?? '',
    reserved: account.reserved_amount ?? '',
    cardId: account.card_product_id ?? '',
    feePct: rateToPercent(account.card_fee_rate),
    rewardPct: rateToPercent(account.card_reward_rate),
    statementDay: account.statement_day?.toString() ?? '',
    dueDay: account.payment_due_day?.toString() ?? '',
    startDate: account.start_date ?? '',
    maturityDate: account.maturity_date ?? '',
    ratePct: rateToPercent(account.interest_rate),
    autoRenew: account.auto_renew ?? false,
    foreignTxn: account.foreign_txn_enabled == null ? '' : (account.foreign_txn_enabled ? 'yes' : 'no'),
    avgCost: account.avg_cost_rate ?? '',
  }
}

const isAmount = (value: string) => /^\d+(\.\d+)?$/.test(value)
const day = (value: string) => (value === '' ? null : Number(value))

/** 手動帳戶的新增／編輯：選銀行、選卡片自動帶入費率，定存與信用卡有各自的細節。 */
export function AccountForm({ banks, cards, account, onSaved, onCancel }: Props) {
  const [form, setForm] = useState<Form>(() => initial(account, banks))
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const set = (patch: Partial<Form>) => setForm((f) => ({ ...f, ...patch }))
  const editing = Boolean(account)

  // 選了銀行就只列那家的卡；其他（自行輸入）時列出全部，依銀行分組
  const bankCards = useMemo(() => cards.filter((c) => form.bankId === OTHER || c.bank_id === form.bankId),
    [cards, form.bankId])
  const bankName = (id: string) => banks.find((b) => b.id === id)?.short_name ?? id
  const isForeign = form.currency !== 'TWD' && (form.type === 'fx_deposit' || form.type === 'savings')
  const card = cards.find((c) => c.id === form.cardId)
  const currencies = form.type === 'fx_deposit' ? FOREIGN : ['TWD', ...FOREIGN]

  function chooseCard(cardId: string) {
    const chosen = cards.find((c) => c.id === cardId)
    set({ cardId, feePct: rateToPercent(chosen?.overseas_fee_rate) || form.feePct,
      rewardPct: chosen ? rateToPercent(chosen.reward_rate) : form.rewardPct })
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    const amount = form.amount.trim()
    if (!isAmount(amount)) { setError('金額請輸入非負數字，例如 50000 或 1234.56。'); return }
    if (form.reserved && !isAmount(form.reserved)) { setError('保留金額請輸入非負數字。'); return }
    if (isForeign && form.avgCost && !isAmount(form.avgCost)) { setError('平均買入匯率請輸入數字，例如 32.1。'); return }
    const rates: Record<string, string | null> = {}
    for (const [key, value] of [['card_fee_rate', form.feePct], ['card_reward_rate', form.rewardPct],
      ['interest_rate', form.ratePct]] as const) {
      if (value === '') { rates[key] = null; continue }
      const rate = percentToRate(value)
      if (rate === null) { setError('百分比請輸入數字，例如 1.5。'); return }
      rates[key] = rate
    }
    if (form.bankId === OTHER && !form.bankName.trim()) { setError('請輸入銀行或帳戶名稱。'); return }
    const bank = banks.find((b) => b.id === form.bankId)
    const body: Record<string, unknown> = {
      bank_code: bank ? bank.short_name : form.bankName.trim(),
      bank_id: bank ? bank.id : null,
      nickname: form.nickname.trim() || null,
      ...(form.type === 'credit_card'
        ? { balance: '0', available_amount: amount, card_product_id: form.cardId || null,
            card_fee_rate: rates.card_fee_rate, card_reward_rate: rates.card_reward_rate,
            statement_day: day(form.statementDay), payment_due_day: day(form.dueDay),
            foreign_txn_enabled: form.foreignTxn === '' ? null : form.foreignTxn === 'yes' }
        : { balance: amount, reserved_amount: form.reserved || null,
            avg_cost_rate: isForeign && form.avgCost ? form.avgCost : null,
            ...(form.type !== 'savings' ? { interest_rate: rates.interest_rate } : {}) }),
      ...(form.type === 'savings'
        ? { start_date: form.startDate || null, maturity_date: form.maturityDate || null,
            interest_rate: rates.interest_rate, auto_renew: form.autoRenew }
        : {}),
    }
    if (!editing) Object.assign(body, { type: form.type, currency: form.currency })
    setBusy(true); setError('')
    try {
      const result = await api<{ plan_update?: PlanUpdate }>(editing ? `/accounts/${account!.id}` : '/accounts', {
        method: editing ? 'PATCH' : 'POST', body: JSON.stringify(body) })
      if (!editing) setForm(initial(undefined, banks))
      onSaved(result.data.plan_update)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '發生未預期的錯誤。')
    } finally { setBusy(false) }
  }

  return <form className="b-form" onSubmit={submit}>
    <h3>{editing ? `編輯「${account!.nickname || account!.bank_code}」` : '手動新增帳戶'}</h3>
    <div className="b-fields">
      <label>銀行<select value={form.bankId} onChange={(e) => set({ bankId: e.target.value, cardId: '' })}>
        {banks.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
        <option value={OTHER}>其他（自行輸入）</option>
      </select></label>
      {form.bankId === OTHER && <label>銀行／名稱<input required maxLength={32} value={form.bankName}
        onChange={(e) => set({ bankName: e.target.value })} placeholder="例如 土地銀行" /></label>}
      <label>類型<select value={form.type} disabled={editing}
        onChange={(e) => {
          const type = e.target.value as AccountType
          set({ type, currency: type === 'fx_deposit' ? 'USD' : (type === 'credit_card' ? 'TWD' : form.currency) })
        }}>
        {Object.entries(accountTypeNames).map(([value, name]) => <option key={value} value={value}>{name}</option>)}
      </select></label>
      {form.type !== 'credit_card' && <label>幣別<select value={form.currency} disabled={editing}
        onChange={(e) => set({ currency: e.target.value })}>
        {currencies.map((c) => <option key={c}>{c}</option>)}
      </select></label>}
      <label>{form.type === 'credit_card' ? '可用額度（TWD）' : '餘額'}<input required inputMode="decimal"
        value={form.amount} onChange={(e) => set({ amount: e.target.value.trim() })} placeholder="0" /></label>
      <label>暱稱（選填）<input maxLength={80} value={form.nickname}
        onChange={(e) => set({ nickname: e.target.value })} placeholder="例如 學費專戶" /></label>
    </div>

    {form.type === 'credit_card' && <fieldset className="b-choose">
      <legend>信用卡</legend>
      <div className="b-fields">
        <label>卡片<select value={form.cardId} onChange={(e) => chooseCard(e.target.value)}>
          <option value="">其他卡片（自行輸入費率）</option>
          {form.bankId === OTHER
            ? [...new Set(bankCards.map((c) => c.bank_id))].map((id) => <optgroup key={id} label={bankName(id)}>
                {bankCards.filter((c) => c.bank_id === id).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </optgroup>)
            : bankCards.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select></label>
        <label>海外交易手續費（%）<input inputMode="decimal" value={form.feePct}
          onChange={(e) => set({ feePct: e.target.value.trim() })} placeholder="1.5" /></label>
        <label>回饋（%）<input inputMode="decimal" value={form.rewardPct}
          onChange={(e) => set({ rewardPct: e.target.value.trim() })} placeholder="0" /></label>
        <label>結帳日<input type="number" min={1} max={31} value={form.statementDay}
          onChange={(e) => set({ statementDay: e.target.value })} placeholder="每月幾號" /></label>
        <label>繳款截止日<input type="number" min={1} max={31} value={form.dueDay}
          onChange={(e) => set({ dueDay: e.target.value })} placeholder="每月幾號" /></label>
        <label>國外交易／網路交易<select value={form.foreignTxn}
          onChange={(e) => set({ foreignTxn: e.target.value as Form['foreignTxn'] })}>
          <option value="">不確定</option>
          <option value="yes">已開啟</option>
          <option value="no">未開啟</option>
        </select></label>
      </div>
      {card && <p className="b-muted b-source">
        <span className={`b-tag ${card.verification === 'official' ? 'b-tag-selected' : 'b-tag-warn'}`}>
          {verificationNames[card.verification]}</span> {card.reward_note}
        {card.online_overseas_reward === false && <> 海外回饋只限實體商店，線上繳學費不計回饋。</>}
        {card.valid_until && <> 活動到 {card.valid_until}。</>}
        {card.source_urls.map((u, i) => <a key={u} href={u} target="_blank" rel="noreferrer"> 來源{i + 1}</a>)}
      </p>}
      {bankCards.length === 0 && form.bankId !== OTHER && <p className="b-muted">這家銀行還沒有整理卡片資料，可選「其他卡片」自行輸入費率。</p>}
      <p className="b-muted">填結帳日與繳款日後，現金流會把刷卡款排在實際繳款的月份。國外交易未開啟的卡不會列入付款比較。</p>
    </fieldset>}

    {form.type === 'savings' && <fieldset className="b-choose">
      <legend>定存</legend>
      <div className="b-fields">
        <label>起存日<input type="date" value={form.startDate} onChange={(e) => set({ startDate: e.target.value })} /></label>
        <label>到期日<input type="date" value={form.maturityDate} onChange={(e) => set({ maturityDate: e.target.value })} /></label>
        <label>年利率（%）<input inputMode="decimal" value={form.ratePct}
          onChange={(e) => set({ ratePct: e.target.value.trim() })} placeholder="1.7" /></label>
      </div>
      <label className="b-check"><input type="checkbox" checked={form.autoRenew}
        onChange={(e) => set({ autoRenew: e.target.checked })} />到期自動續存</label>
      <p className="b-muted">定存到期前不算可用資金：只會分配給最晚匯出日在到期日之後的款項；台幣定存到期當月計入現金流收入。</p>
    </fieldset>}

    {isForeign && <label className="b-form">平均買入匯率（選填，台幣／每 1 {form.currency}）<input inputMode="decimal"
      value={form.avgCost} onChange={(e) => set({ avgCost: e.target.value.trim() })} placeholder="例如 32.1" />
      <small className="b-muted">只用來顯示這筆外幣相對當初買入的匯差；比較付款方式時用現在的價值計算，不受當初成本影響。</small></label>}

    {(form.type === 'deposit' || form.type === 'fx_deposit') && <label className="b-form">活存年利率（%，選填）<input inputMode="decimal"
      value={form.ratePct} onChange={(e) => set({ ratePct: e.target.value.trim() })} placeholder="例如 0.6" />
      <small className="b-muted">用來估機會成本：錢晚一點付出去（例如刷卡到繳款日才扣款）能多領的利息，以及留著外幣不用多領的利息。</small></label>}

    {form.type !== 'credit_card' && <label className="b-form">保留不動用的金額（選填）<input inputMode="decimal"
      value={form.reserved} onChange={(e) => set({ reserved: e.target.value.trim() })}
      placeholder="例如 生活費緩衝 50000" /></label>}

    {error && <p role="alert" className="b-error-text">{error}</p>}
    <div className="b-actions">
      <button type="submit" disabled={busy}>{busy ? '儲存中…' : (editing ? '儲存變更' : '新增帳戶')}</button>
      {onCancel && <button type="button" className="b-secondary" onClick={onCancel}>取消</button>}
    </div>
  </form>
}
