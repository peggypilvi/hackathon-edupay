import { useEffect, useState } from 'react'
import { DeleteObligationDialog, type DeleteTarget } from './DeleteObligationDialog'
import { planUpdateMessage } from './planUpdate'
import './payments.css'

type Status = 'funding_pending' | 'funding_partial' | 'ready' | 'sent' | 'received'

type Evidence = {
  document_id?: string | null
  page_number?: number | null
  quote?: string | null
}

type Obligation = {
  id: string
  name: string
  payee: string | null
  currency: string
  gross_amount: string
  net_amount: string
  due_date: string
  latest_send_date: string
  allowed_methods: string[]
  reference_no: string | null
  recipient_details: Record<string, string>
  source_evidence: Evidence[]
  status: Status
  revision: number
}

type EditForm = {
  name: string
  payee: string
  gross_amount: string
  due_date: string
  allowed_methods: string[]
  reference_no: string
  recipient_details: Record<string, string>
}

// The only recipient keys the remittance draft (H2) reads.
const RECIPIENT_FIELDS: { key: string; label: string }[] = [
  { key: 'recipient_name', label: '收款人名稱' },
  { key: 'recipient_bank_code', label: '收款銀行代碼（SWIFT／銀行代碼）' },
  { key: 'account_number', label: '收款帳號' },
]

const LOCKED: Status[] = ['sent', 'received']
const PENDING: Status[] = ['funding_pending', 'funding_partial', 'ready']

// Sent and received stay separate: sending money does not mean the payee has received it (F8).
const OBLIGATION_GROUPS: {
  key: string
  title: string
  statuses: Status[]
  newestFirst: boolean
  collapsed: boolean
  note?: string
}[] = [
  { key: 'pending', title: '待繳款項', statuses: PENDING, newestFirst: false, collapsed: false },
  {
    key: 'sent', title: '已匯出，等待收款確認', statuses: ['sent'], newestFirst: false, collapsed: false,
    note: '匯出不代表對方已收到款項；確認收到後，請把狀態改為「已收款」。',
  },
  { key: 'received', title: '已繳清', statuses: ['received'], newestFirst: true, collapsed: true },
]

// Local calendar date as YYYY-MM-DD, comparable with the API's due_date strings.
function localToday(): string {
  const now = new Date()
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`
}

function isOverdue(item: Obligation, today: string): boolean {
  return PENDING.includes(item.status) && item.due_date < today
}

function groupRows(items: Obligation[], group: (typeof OBLIGATION_GROUPS)[number]): Obligation[] {
  return items
    .filter((item) => group.statuses.includes(item.status))
    .sort((a, b) => (group.newestFirst ? b.due_date.localeCompare(a.due_date) : a.due_date.localeCompare(b.due_date))
      || a.name.localeCompare(b.name))
}

/** Thousands separators on a decimal string. String-only: amounts are never turned into numbers. */
function formatMoney(value: string): string {
  const [whole, fraction] = value.split('.')
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',')
  const decimals = fraction?.replace(/0+$/, '')
  return decimals ? `${grouped}.${decimals}` : grouped
}

/** Collapsed list of the document quotes behind a record. Internal document ids are not shown. */
function SourceList({ evidence, names }: { evidence: Evidence[]; names: Record<string, string> }) {
  const quoted = evidence.filter((entry) => entry.quote)
  if (!quoted.length) {
    const files = [...new Set(evidence.map((entry) => entry.document_id && names[entry.document_id]).filter(Boolean))]
    return <span className="a-sources-none">{evidence.length ? `來自上傳文件${files.length ? `：${files.join('、')}` : ''}` : '手動輸入'}</span>
  }
  return <details className="a-sources">
    <summary>文件來源（{quoted.length}）</summary>
    <ul>{quoted.map((entry, index) => {
      const file = entry.document_id ? names[entry.document_id] : undefined
      return <li key={index}>
        {file && <span className="a-source-file">{file}</span>}
        {entry.page_number ? <span className="a-source-page">第 {entry.page_number} 頁</span> : null}「{entry.quote}」
      </li>
    })}</ul>
  </details>
}

// Payment method codes the payment comparison (B) understands, in its order.
const PAYMENT_METHODS: { code: string; label: string }[] = [
  { code: 'wire', label: '國際電匯' },
  { code: 'card', label: '信用卡' },
  { code: 'third_party', label: '第三方支付' },
  { code: 'ach', label: 'ACH／電子支票' },
]
const METHOD_CODES = PAYMENT_METHODS.map(({ code }) => code)

function unknownMethods(item: Obligation): string[] {
  return item.allowed_methods.filter((method) => !METHOD_CODES.includes(method))
}

function toForm(item: Obligation): EditForm {
  return {
    name: item.name,
    payee: item.payee ?? '',
    gross_amount: item.gross_amount,
    due_date: item.due_date,
    allowed_methods: item.allowed_methods.filter((method) => METHOD_CODES.includes(method)),
    reference_no: item.reference_no ?? '',
    recipient_details: { ...item.recipient_details },
  }
}

type Income = {
  id: string
  name: string
  currency: string
  amount: string
  expected_date: string | null
  condition: string | null
  status: 'pending_review' | 'confirmed'
  source_evidence: Evidence[]
}

type Deduction = {
  id: string
  obligation_id: string
  amount: string
  currency: string
  condition: string | null
  effective_status: 'pending_review' | 'confirmed'
  source_evidence: Evidence[]
}

type ReviewStatus = 'pending_review' | 'confirmed'
const REVIEW_STATUS_NAMES: Record<ReviewStatus, string> = { pending_review: '待確認', confirmed: '已確認' }

// One inline form at a time for a deduction or an income.
type ItemEdit =
  | { kind: 'deduction'; id: string; amount: string; condition: string; status: ReviewStatus }
  | { kind: 'income'; id: string; name: string; amount: string; expected_date: string; condition: string; status: ReviewStatus }

// What the delete dialog is about to remove.
type PendingDelete =
  | { kind: 'obligation'; item: Obligation }
  | { kind: 'deduction'; item: Deduction; obligation: Obligation }
  | { kind: 'income'; item: Income }

function deleteTarget(pending: PendingDelete | null): DeleteTarget | null {
  if (!pending) return null
  if (pending.kind === 'obligation') {
    const { item } = pending
    return {
      title: `刪除「${item.name}」？`,
      summary: `${item.currency} ${formatMoney(item.net_amount)} · 截止日 ${item.due_date}`,
      removed: ['這筆款項', '掛在這筆款項上的抵扣', '已選的付款方案'],
      kept: ['收入', '其他款項'],
      note: '付款方案與換匯計畫會重新規劃。刪錯了可以重新上傳並確認同一份文件，款項會再建立。',
    }
  }
  if (pending.kind === 'deduction') {
    const { item, obligation } = pending
    return {
      title: `刪除「${obligation.name}」的這筆抵扣？`,
      summary: `${item.currency} ${formatMoney(item.amount)} · ${REVIEW_STATUS_NAMES[item.effective_status]}`,
      removed: ['這筆抵扣'],
      kept: ['這筆款項與它的其他抵扣', '收入'],
      note: item.effective_status === 'confirmed'
        ? `刪除後應繳金額會增加 ${item.currency} ${formatMoney(item.amount)}，付款方案與換匯計畫會重新規劃。`
        : '這筆抵扣尚未確認，刪除不會改變應繳金額。',
    }
  }
  const { item } = pending
  return {
    title: `刪除收入「${item.name}」？`,
    summary: `${item.currency} ${formatMoney(item.amount)} · 預計入帳 ${item.expected_date ?? '日期未定'}`,
    removed: ['這筆收入'],
    kept: ['所有款項與抵扣', '其他收入'],
    note: '現金流會改用剩下的收入計算。刪錯了可以重新上傳並確認同一份文件，收入會再建立。',
  }
}

type Envelope<T> = { data: T; revision: number }
type PageState = 'loading' | 'ready' | 'error'

const statusNames: Record<Obligation['status'], string> = {
  funding_pending: '待備款',
  funding_partial: '部分備款',
  ready: '可付款',
  sent: '已匯出',
  received: '已收款',
}

function isStatus(value: string): value is Status {
  return Object.prototype.hasOwnProperty.call(statusNames, value)
}

async function getData<T>(path: string): Promise<Envelope<T>> {
  const response = await fetch(path)
  const payload = await response.json()
  if (!response.ok) throw new Error(payload.error?.message ?? '無法載入資料。')
  return payload
}

export function PaymentsPage({ refreshKey = 0 }: { refreshKey?: number }) {
  const [state, setState] = useState<PageState>('loading')
  const [obligations, setObligations] = useState<Obligation[]>([])
  const [incomes, setIncomes] = useState<Income[]>([])
  const [incomeRevision, setIncomeRevision] = useState(1)
  const [deductions, setDeductions] = useState<Deduction[]>([])
  const [documentNames, setDocumentNames] = useState<Record<string, string>>({})
  const [itemEdit, setItemEdit] = useState<ItemEdit | null>(null)
  const [itemSaving, setItemSaving] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [deleting, setDeleting] = useState<PendingDelete | null>(null)
  const [deleteBusy, setDeleteBusy] = useState(false)
  const [deleteError, setDeleteError] = useState('')
  const [editing, setEditing] = useState<string | null>(null)
  const [form, setForm] = useState<EditForm | null>(null)
  const [saving, setSaving] = useState(false)
  const today = localToday()

  async function fetchAll() {
    const [obligationData, incomeData, deductionData, documentData] = await Promise.all([
      getData<Obligation[]>('/api/v1/obligations'),
      getData<Income[]>('/api/v1/incomes'),
      getData<Deduction[]>('/api/v1/deductions'),
      // File names only label sources; the page still works without them.
      getData<{ id: string; filename: string }[]>('/api/v1/documents').catch(() => ({ data: [], revision: 0 })),
    ])
    setDocumentNames(Object.fromEntries(documentData.data.map((document) => [document.id, document.filename])))
    setObligations(obligationData.data)
    setIncomes(incomeData.data)
    setIncomeRevision(incomeData.revision)
    setDeductions(deductionData.data)
  }

  async function load() {
    setState('loading')
    setError('')
    try {
      await fetchAll()
      setState('ready')
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '無法載入繳費資料。')
      setState('error')
    }
  }

  // Every A write bumps the user revision that incomes are checked against, so reload quietly
  // after a change instead of patching each list by hand.
  async function refresh() {
    try {
      await fetchAll()
    } catch {
      setError('資料已更新，但重新載入失敗，請按「重新載入」。')
    }
  }

  async function send(path: string, method: 'PATCH' | 'DELETE', body?: object) {
    const response = await fetch(path, {
      method,
      headers: body ? { 'Content-Type': 'application/json' } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    })
    const payload = await response.json()
    if (!response.ok) {
      const code = payload.error?.code
      if (code === 'STALE_REVISION') throw new Error('資料已在別處更新，請重新載入後再試一次。')
      if (code === 'OBLIGATION_LOCKED') throw new Error('已匯出或已收款的款項與其抵扣不能修改。')
      if (code === 'VALIDATION_ERROR') throw new Error('資料格式不正確：名稱不可空白，金額須大於 0。')
      throw new Error(payload.error?.message ?? '更新失敗。')
    }
    return payload.data
  }

  function startItemEdit(edit: ItemEdit) {
    setError('')
    setNotice('')
    setItemEdit(edit)
  }

  async function saveItemEdit() {
    if (!itemEdit) return
    setItemSaving(true)
    setError('')
    try {
      let data
      if (itemEdit.kind === 'deduction') {
        const deduction = deductions.find((row) => row.id === itemEdit.id)
        const obligation = obligations.find((row) => row.id === deduction?.obligation_id)
        if (!deduction || !obligation) throw new Error('找不到這筆抵扣，請重新載入。')
        data = await send(`/api/v1/deductions/${itemEdit.id}`, 'PATCH', {
          expected_revision: obligation.revision,
          amount: itemEdit.amount,
          condition: itemEdit.condition,
          effective_status: itemEdit.status,
        })
      } else {
        data = await send(`/api/v1/incomes/${itemEdit.id}`, 'PATCH', {
          expected_revision: incomeRevision,
          name: itemEdit.name,
          amount: itemEdit.amount,
          expected_date: itemEdit.expected_date || null,
          condition: itemEdit.condition,
          status: itemEdit.status,
        })
      }
      setItemEdit(null)
      setNotice(planUpdateMessage(data.plan_update) ?? '已儲存。')
      await refresh()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '更新失敗。')
    } finally {
      setItemSaving(false)
    }
  }

  useEffect(() => { void load() }, [refreshKey])

  function startEdit(item: Obligation) {
    setError('')
    setNotice('')
    setEditing(item.id)
    setForm(toForm(item))
  }

  async function saveEdit(item: Obligation) {
    if (!form) return
    if (!form.allowed_methods.length) {
      setError('請至少勾選一種收款方接受的付款方式。')
      return
    }
    setSaving(true)
    setError('')
    try {
      const response = await fetch(`/api/v1/obligations/${item.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          expected_revision: item.revision,
          name: form.name,
          payee: form.payee || null,
          gross_amount: form.gross_amount,
          due_date: form.due_date,
          allowed_methods: form.allowed_methods,
          reference_no: form.reference_no || null,
          recipient_details: Object.fromEntries(
            Object.entries(form.recipient_details).filter(([, value]) => value.trim())),
        }),
      })
      const payload = await response.json()
      if (!response.ok) {
        if (payload.error?.code === 'STALE_REVISION') throw new Error('款項已在別處更新，請重新載入後再編輯。')
        if (payload.error?.code === 'OBLIGATION_LOCKED') throw new Error('已匯出或已收款的款項不能編輯。')
        if (payload.error?.code === 'VALIDATION_ERROR') throw new Error('資料格式不正確：名稱不可空白，金額須大於 0。')
        throw new Error(payload.error?.message ?? '款項更新失敗。')
      }
      const { plan_update: planUpdate, ...updated } = payload.data
      setObligations((current) => current.map((row) => row.id === item.id ? updated : row))
      setNotice(planUpdateMessage(planUpdate) ?? '')
      setEditing(null)
      setForm(null)
      await refresh()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '款項更新失敗。')
    } finally {
      setSaving(false)
    }
  }

  async function changeStatus(item: Obligation, status: Obligation['status']) {
    setError('')
    try {
      const response = await fetch(`/api/v1/obligations/${item.id}/status`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ status, expected_revision: item.revision }),
      })
      const payload = await response.json()
      if (!response.ok) throw new Error(payload.error?.message ?? '狀態更新失敗。')
      setObligations((current) => current.map((row) =>
        row.id === item.id ? payload.data : row))
      await refresh()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '狀態更新失敗。')
    }
  }

  function askDelete(pending: PendingDelete) {
    setDeleteError('')
    setDeleting(pending)
  }
  async function confirmDelete() {
    const pending = deleting
    if (!pending) return
    setDeleteBusy(true)
    setDeleteError('')
    try {
      let data
      let label
      if (pending.kind === 'obligation') {
        data = await send(`/api/v1/obligations/${pending.item.id}?expected_revision=${pending.item.revision}`, 'DELETE')
        label = `已刪除「${pending.item.name}」。`
        if (editing === pending.item.id) {
          setEditing(null)
          setForm(null)
        }
      } else if (pending.kind === 'deduction') {
        data = await send(`/api/v1/deductions/${pending.item.id}?expected_revision=${pending.obligation.revision}`, 'DELETE')
        label = `已刪除「${pending.obligation.name}」的一筆抵扣。`
      } else {
        data = await send(`/api/v1/incomes/${pending.item.id}?expected_revision=${incomeRevision}`, 'DELETE')
        label = `已刪除收入「${pending.item.name}」。`
      }
      if (itemEdit?.id === pending.item.id) setItemEdit(null)
      setError('')
      setNotice(`${label}${planUpdateMessage(data.plan_update) ?? ''}`)
      setDeleting(null)
      await refresh()
    } catch (caught) {
      setDeleteError(caught instanceof Error ? caught.message : '刪除失敗。')
    } finally {
      setDeleteBusy(false)
    }
  }

  function itemEditFooter(note: string) {
    return <div className="a-form-footer">
      <p className="a-muted">{note}</p>
      <div className="a-form-actions">
        <button disabled={itemSaving}>{itemSaving ? '儲存中…' : '儲存修改'}</button>
        <button type="button" className="a-secondary" disabled={itemSaving} onClick={() => setItemEdit(null)}>取消</button>
      </div>
    </div>
  }

  function renderDeductions(item: Obligation, locked: boolean) {
    const rows = deductions.filter((row) => row.obligation_id === item.id)
    if (!rows.length) return null
    const confirmed = rows.filter((row) => row.effective_status === 'confirmed').length
    const pending = rows.length - confirmed
    const counts = [confirmed && `${confirmed} 筆已確認`, pending && `${pending} 筆待確認`].filter(Boolean).join('、')
    // Uncontrolled on purpose: once opened it stays open across saves and quiet reloads.
    return <details className="a-subitems">
      <summary>抵扣（{counts}）</summary>
      <ul>{rows.map((row) => {
        const edit = itemEdit?.kind === 'deduction' && itemEdit.id === row.id ? itemEdit : null
        return <li key={row.id} className="a-subitem">
          <div className="a-subitem-main">
            <strong>− {row.currency} {formatMoney(row.amount)}</strong>
            <span className={`a-badge ${row.effective_status === 'confirmed' ? 'a-badge-received' : ''}`}>
              {REVIEW_STATUS_NAMES[row.effective_status]}</span>
            {row.condition && <span className="a-muted">{row.condition}</span>}
            {row.effective_status !== 'confirmed' && <span className="a-muted">（未確認的抵扣不會從應繳金額扣除）</span>}
          </div>
          {!edit && !locked && <div className="a-subitem-actions">
            <button className="a-secondary" onClick={() => startItemEdit({
              kind: 'deduction', id: row.id, amount: row.amount, condition: row.condition ?? '', status: row.effective_status,
            })}>編輯</button>
            <button className="a-delete" onClick={() => askDelete({ kind: 'deduction', item: row, obligation: item })}>刪除</button>
          </div>}
          {edit && <form className="a-form" onSubmit={(event) => { event.preventDefault(); void saveItemEdit() }}>
            <div className="a-fields">
              <label>金額（{row.currency}）<input inputMode="decimal" value={edit.amount}
                onChange={(event) => setItemEdit({ ...edit, amount: event.target.value })} /></label>
              <label>條件<input value={edit.condition} onChange={(event) => setItemEdit({ ...edit, condition: event.target.value })} /></label>
              <label>狀態<select value={edit.status} onChange={(event) => setItemEdit({ ...edit, status: event.target.value as ReviewStatus })}>
                <option value="pending_review">待確認（不扣除）</option>
                <option value="confirmed">已確認（從應繳金額扣除）</option>
              </select></label>
            </div>
            {itemEditFooter('幣別與對應的款項不能修改；掛錯款項請刪除後重新匯入。')}
          </form>}
        </li>
      })}</ul>
    </details>
  }

  function renderIncome(item: Income) {
    const edit = itemEdit?.kind === 'income' && itemEdit.id === item.id ? itemEdit : null
    return <li className="a-record" key={item.id}>
      <div className="a-record-main">
        <div className="a-record-head">
          <strong>{item.name}</strong>
          <span className={`a-badge ${item.status === 'confirmed' ? 'a-badge-received' : ''}`}>
            {REVIEW_STATUS_NAMES[item.status]}</span>
        </div>
        <dl className="a-record-meta">
          <div><dt>預計入帳</dt><dd>{item.expected_date ?? '日期未定'}</dd></div>
          {item.condition && <div><dt>條件</dt><dd>{item.condition}</dd></div>}
        </dl>
      </div>
      <div className="a-record-amount">
        <span className="a-amount-label">金額</span>
        <strong>{item.currency} {formatMoney(item.amount)}</strong>
      </div>
      <div className="a-record-footer">
        <SourceList evidence={item.source_evidence} names={documentNames} />
        {!edit && <div className="a-record-actions">
          <button className="a-secondary" onClick={() => startItemEdit({
            kind: 'income', id: item.id, name: item.name, amount: item.amount,
            expected_date: item.expected_date ?? '', condition: item.condition ?? '', status: item.status,
          })}>編輯</button>
          <button className="a-delete" onClick={() => askDelete({ kind: 'income', item })}>刪除</button>
        </div>}
      </div>
      {edit && <form className="a-form" onSubmit={(event) => { event.preventDefault(); void saveItemEdit() }}>
        <div className="a-fields">
          <label>名稱<input value={edit.name} onChange={(event) => setItemEdit({ ...edit, name: event.target.value })} /></label>
          <label>金額（{item.currency}）<input inputMode="decimal" value={edit.amount}
            onChange={(event) => setItemEdit({ ...edit, amount: event.target.value })} /></label>
          <label>預計入帳日<input type="date" value={edit.expected_date}
            onChange={(event) => setItemEdit({ ...edit, expected_date: event.target.value })} /></label>
          <label>條件<input value={edit.condition} onChange={(event) => setItemEdit({ ...edit, condition: event.target.value })} /></label>
          <label>狀態<select value={edit.status} onChange={(event) => setItemEdit({ ...edit, status: event.target.value as ReviewStatus })}>
            <option value="pending_review">待確認</option>
            <option value="confirmed">已確認</option>
          </select></label>
        </div>
        {itemEditFooter('幣別不能修改，幣別錯誤請刪除後重新匯入。日期留空代表日期未定。')}
      </form>}
    </li>
  }

  function renderRecord(item: Obligation) {
    const net = formatMoney(item.net_amount)
    const gross = formatMoney(item.gross_amount)
    const locked = LOCKED.includes(item.status)
    return <li className="a-record" key={item.id}>
      <div className="a-record-main">
        <div className="a-record-head">
          <strong>{item.name}</strong>
          <span className={`a-badge a-badge-${item.status}`}>{statusNames[item.status]}</span>
          {isOverdue(item, today) && <span className="a-badge a-badge-overdue">已過截止日</span>}
        </div>
        <dl className="a-record-meta">
          <div><dt>收款方</dt><dd>{item.payee ?? '未提供'}</dd></div>
          <div><dt>截止日</dt><dd>{item.due_date}</dd></div>
          <div><dt>最晚匯出</dt><dd>{item.latest_send_date}</dd></div>
        </dl>
        {unknownMethods(item).length > 0 && <p className="a-error a-record-warning">
          付款方式無法辨識（{unknownMethods(item).join('、')}），付款比較會判定為不可行，請按「編輯」重新勾選。</p>}
      </div>
      <div className="a-record-amount">
        <span className="a-amount-label">應繳</span>
        <strong>{item.currency} {net}</strong>
        {net !== gross && <span>原始 {item.currency} {gross}，已扣除確認的抵扣</span>}
      </div>
      <div className="a-record-footer">
        <SourceList evidence={item.source_evidence} names={documentNames} />
        <div className="a-record-actions">
          <label>狀態
            <select value={item.status} onChange={(event) => {
              if (isStatus(event.target.value)) void changeStatus(item, event.target.value)
            }}>
              {Object.entries(statusNames).map(([value, label]) =>
                <option key={value} value={value}>{label}</option>)}
            </select>
          </label>
          {editing !== item.id && <button className="a-secondary" disabled={locked}
            title={locked ? '已匯出或已收款的款項不能編輯' : undefined}
            onClick={() => startEdit(item)}>編輯</button>}
          {!locked && <button className="a-delete" onClick={() => askDelete({ kind: 'obligation', item })}>刪除</button>}
        </div>
      </div>
      {renderDeductions(item, locked)}
      {editing === item.id && form && <form className="a-form" onSubmit={(event) => {
        event.preventDefault()
        void saveEdit(item)
      }}>
        <div className="a-fields">
          <label>名稱<input value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} /></label>
          <label>收款方<input value={form.payee} onChange={(event) => setForm({ ...form, payee: event.target.value })} /></label>
          <label>金額（{item.currency}）<input inputMode="decimal" value={form.gross_amount}
            onChange={(event) => setForm({ ...form, gross_amount: event.target.value })} /></label>
          <label>截止日<input type="date" value={form.due_date} onChange={(event) => setForm({ ...form, due_date: event.target.value })} /></label>
          <label>參考編號<input value={form.reference_no} onChange={(event) => setForm({ ...form, reference_no: event.target.value })} /></label>
          <fieldset>
            <legend>收款方接受的付款方式</legend>
            {PAYMENT_METHODS.map(({ code, label }) => <label className="a-check" key={code}>
              <input type="checkbox" checked={form.allowed_methods.includes(code)} onChange={(event) => setForm({
                ...form,
                allowed_methods: METHOD_CODES.filter((method) => method === code
                  ? event.target.checked : form.allowed_methods.includes(method)),
              })} />{label}</label>)}
          </fieldset>
          {RECIPIENT_FIELDS.map(({ key, label }) => <label key={key}>{label}
            <input value={form.recipient_details[key] ?? ''} onChange={(event) => setForm({
              ...form, recipient_details: { ...form.recipient_details, [key]: event.target.value },
            })} /></label>)}
        </div>
        <p className="a-muted">幣別不能修改，幣別錯誤請重新匯入。修改金額或截止日後，已選的付款方案與換匯計畫需要重新確認；文件原文僅供參考。</p>
        <div className="a-form-actions">
          <button disabled={saving}>{saving ? '儲存中…' : '儲存修改'}</button>
          <button type="button" className="a-secondary" disabled={saving} onClick={() => { setEditing(null); setForm(null) }}>取消</button>
        </div>
      </form>}
    </li>
  }

  return (
    <section className="a-panel" aria-labelledby="payments-title">
      <div className="a-heading">
        <div><h2 id="payments-title">繳費總覽</h2><p className="a-muted">收入獨立列示，不會重複作為抵扣。</p></div>
        <button className="a-secondary" onClick={() => void load()}>重新載入</button>
      </div>
      {state === 'loading' && <p role="status">正在載入繳費資料…</p>}
      {state === 'error' && <p role="alert" className="a-error">{error}</p>}
      {state === 'ready' && <>
        {error && <p role="alert" className="a-error">{error}</p>}
        {notice && <p role="status" className="a-success">{notice}</p>}
        {!obligations.length
          ? <p className="a-empty">目前沒有已確認的款項。上傳文件或手動輸入後，款項會出現在這裡。</p>
          : OBLIGATION_GROUPS.map((group) => {
            const rows = groupRows(obligations, group)
            if (!rows.length && group.key !== 'pending') return null
            const list = !rows.length
              ? <p className="a-empty">目前沒有待繳款項。</p>
              : <ul className="a-records">{rows.map(renderRecord)}</ul>
            const heading = <h3>{group.title}<span className="a-count">{rows.length}</span></h3>
            return group.collapsed
              ? <details className="a-group" key={group.key}><summary>{heading}</summary>{group.note && <p className="a-muted">{group.note}</p>}{list}</details>
              : <section className="a-group" key={group.key}>{heading}{group.note && <p className="a-muted">{group.note}</p>}{list}</section>
          })}
        <section className="a-group">
          <h3>收入<span className="a-count">{incomes.length}</span></h3>
          {!incomes.length
            ? <p className="a-empty">目前沒有收入資料。</p>
            : <ul className="a-records">{incomes.map(renderIncome)}</ul>}
        </section>
      </>}
      <DeleteObligationDialog target={deleteTarget(deleting)}
        busy={deleteBusy} error={deleteError} onCancel={() => setDeleting(null)} onConfirm={() => void confirmDelete()} />
    </section>
  )
}
