import { useRef, useState, type DragEvent, type FormEvent } from 'react'
import { planUpdateMessage, type PlanUpdate } from '../payments/planUpdate'
import './documents.css'

type Evidence = {
  document_id?: string | null
  page_number?: number | null
  quote?: string | null
  field_path?: string | null
}

type ObligationDraft = {
  id?: string
  name: string
  payee?: string | null
  currency: string
  gross_amount: string
  due_date: string
  allowed_methods: string[]
  reference_no?: string | null
  recipient_details?: Record<string, string>
  source_document_ids?: string[]
  evidence?: Evidence[]
}

type DeductionDraft = {
  id?: string
  obligation_id: string
  amount: string
  currency: string
  condition?: string | null
  effective_status: 'pending_review' | 'confirmed'
  source_document_id?: string | null
  evidence?: Evidence[]
}

type IncomeDraft = {
  id?: string
  name: string
  currency: string
  amount: string
  expected_date?: string | null
  condition?: string | null
  status: 'pending_review' | 'confirmed'
  source_document_id?: string | null
  evidence?: Evidence[]
}

type DocumentRef = { id: string; filename: string }

type Review = {
  extraction_id: string
  documents?: DocumentRef[]
  extraction_status: string
  validation_errors: string[]
  proposed_obligations: ObligationDraft[]
  deductions: DeductionDraft[]
  incomes: IncomeDraft[]
  excluded: {
    item_type?: 'obligation' | 'deduction' | 'income' | null
    reason: string
    source_document_id?: string | null
    candidate_data: Record<string, string>
    evidence?: Evidence[]
  }[]
  evidence: Evidence[]
}

type ExistingObligation = { id: string; name: string; currency: string; due_date: string; net_amount: string }

// The only recipient keys the remittance draft (H2) reads.
const RECIPIENT_FIELDS: { key: string; label: string }[] = [
  { key: 'recipient_name', label: '收款人名稱' },
  { key: 'recipient_bank_code', label: '收款銀行代碼（SWIFT／銀行代碼）' },
  { key: 'account_number', label: '收款帳號' },
]

// Payment method codes the payment comparison (B) understands, in its order.
const PAYMENT_METHODS: { code: string; label: string }[] = [
  { code: 'wire', label: '國際電匯' },
  { code: 'card', label: '信用卡' },
  { code: 'third_party', label: '第三方支付' },
  { code: 'ach', label: 'ACH／電子支票' },
]
const METHOD_CODES = PAYMENT_METHODS.map(({ code }) => code)

/** Thousands separators on a decimal string. String-only: amounts are never turned into numbers. */
function formatMoney(value: string): string {
  const [whole, fraction] = value.split('.')
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',')
  const decimals = fraction?.replace(/0+$/, '')
  return decimals ? `${grouped}.${decimals}` : grouped
}

/** candidate_data only holds non-empty strings. */
function compact(values: Record<string, string>): Record<string, string> {
  return Object.fromEntries(Object.entries(values).filter(([, value]) => value.trim()))
}

const EXCLUDED_KIND: Record<string, string> = { obligation: '款項', deduction: '抵扣', income: '收入' }

/** Collapsed list of the document quotes behind an item, labelled with the file name.
 * Internal document ids are never shown. */
function Sources({ evidence, names }: { evidence?: Evidence[]; names: Record<string, string> }) {
  const quoted = (evidence ?? []).filter((entry) => entry.quote)
  if (!quoted.length) return null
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

const MANUAL_GROUP = 'manual'
const OTHER_GROUP = 'other'

function firstEvidenceDocument(evidence?: Evidence[]): string | null {
  return evidence?.find((entry) => entry.document_id)?.document_id ?? null
}

/** Which uploaded file an item belongs to on the review page. */
function documentOf(item: { source_document_ids?: string[]; source_document_id?: string | null; evidence?: Evidence[] }): string | null {
  return item.source_document_ids?.[0] ?? item.source_document_id ?? firstEvidenceDocument(item.evidence)
}

type Group = { key: string; title: string; obligations: number[]; deductions: number[]; incomes: number[]; excluded: number[] }

/** Items grouped by uploaded file, in upload order; manual items and unknown sources come last. */
function groupByDocument(review: Review, names: Record<string, string>): Group[] {
  const groups = new Map<string, Group>()
  const groupFor = (documentId: string | null) => {
    const key = documentId && names[documentId] ? documentId : documentId ? OTHER_GROUP : MANUAL_GROUP
    if (!groups.has(key)) {
      const title = key === MANUAL_GROUP ? '手動輸入' : key === OTHER_GROUP ? '其他來源' : names[key]
      groups.set(key, { key, title, obligations: [], deductions: [], incomes: [], excluded: [] })
    }
    return groups.get(key) as Group
  }
  for (const document of review.documents ?? []) groupFor(document.id)  // keep upload order, show empty files too
  review.proposed_obligations.forEach((item, index) => groupFor(documentOf(item)).obligations.push(index))
  review.deductions.forEach((item, index) => groupFor(documentOf(item)).deductions.push(index))
  review.incomes.forEach((item, index) => groupFor(documentOf(item)).incomes.push(index))
  review.excluded.forEach((item, index) => groupFor(documentOf(item)).excluded.push(index))
  const order = [...(review.documents ?? []).map((document) => document.id), OTHER_GROUP, MANUAL_GROUP]
  return order.map((key) => groups.get(key)).filter((group): group is Group => Boolean(group))
}

type Envelope<T> = { data: T; revision: number }

async function request<T>(path: string, init: RequestInit): Promise<Envelope<T>> {
  const response = await fetch(path, init)
  const payload = await response.json()
  if (!response.ok) {
    throw new Error(payload.error?.message ?? '請求失敗，請稍後再試。')
  }
  return payload
}

export function DocumentImport({ onConfirmed }: { onConfirmed?: () => void }) {
  const [files, setFiles] = useState<File[]>([])
  const [dragging, setDragging] = useState(false)
  const fileInput = useRef<HTMLInputElement>(null)

  function clearFiles() {
    setFiles([])
    if (fileInput.current) fileInput.current.value = ''
  }

  function dropFiles(event: DragEvent<HTMLDivElement>) {
    event.preventDefault()
    setDragging(false)
    // Same state as the picker; the server still validates type and size.
    setFiles(Array.from(event.dataTransfer.files))
  }
  const [name, setName] = useState('')
  const [payee, setPayee] = useState('')
  const [currency, setCurrency] = useState('USD')
  const [amount, setAmount] = useState('')
  const [dueDate, setDueDate] = useState('')
  const [deductionAmount, setDeductionAmount] = useState('')
  const [incomeName, setIncomeName] = useState('')
  const [incomeAmount, setIncomeAmount] = useState('')
  const [incomeCurrency, setIncomeCurrency] = useState('TWD')
  const [incomeDate, setIncomeDate] = useState('')
  const [review, setReview] = useState<Envelope<Review> | null>(null)
  const [existing, setExisting] = useState<ExistingObligation[]>([])
  const [linkTargets, setLinkTargets] = useState<Record<number, string>>({})
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)

  async function importDocuments(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError('')
    setMessage('')
    setReview(null)
    const form = new FormData()
    files.forEach((file) => form.append('files', file))
    const obligationId = amount ? crypto.randomUUID() : null
    form.append('manual', JSON.stringify({
      proposed_obligations: obligationId ? [{
        id: obligationId,
        name,
        payee: payee || null,
        currency: currency.toUpperCase(),
        gross_amount: amount,
        due_date: dueDate,
        allowed_methods: ['wire'],
      }] : [],
      deductions: deductionAmount && obligationId ? [{
        obligation_id: obligationId,
        amount: deductionAmount,
        currency: currency.toUpperCase(),
        effective_status: 'pending_review',
      }] : [],
      incomes: incomeAmount ? [{
        name: incomeName,
        currency: incomeCurrency.toUpperCase(),
        amount: incomeAmount,
        expected_date: incomeDate || null,
        status: 'pending_review',
      }] : [],
      excluded: [],
      evidence: [],
    }))
    try {
      const result = await request<Review>('/api/v1/documents/import', { method: 'POST', body: form })
      setReview(result)
      setLinkTargets({})
      // Already confirmed obligations: a deduction found in another document links to one of them.
      request<ExistingObligation[]>('/api/v1/obligations', {})
        .then((listed) => setExisting(listed.data))
        .catch(() => setExisting([]))
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '文件匯入失敗。')
    } finally {
      setBusy(false)
    }
  }

  function updateObligation(index: number, patch: Partial<ObligationDraft>) {
    setReview((current) => current ? {
      ...current,
      data: {
        ...current.data,
        proposed_obligations: current.data.proposed_obligations.map((item, itemIndex) =>
          itemIndex === index ? { ...item, ...patch } : item),
      },
    } : current)
  }

  function updateRecipient(index: number, key: string, value: string) {
    setReview((current) => {
      if (!current) return current
      const item = current.data.proposed_obligations[index]
      const details = { ...(item.recipient_details ?? {}) }
      if (value.trim()) details[key] = value
      else delete details[key]
      return {
        ...current,
        data: {
          ...current.data,
          proposed_obligations: current.data.proposed_obligations.map((entry, entryIndex) =>
            entryIndex === index ? { ...entry, recipient_details: details } : entry),
        },
      }
    })
  }

  function updateDeduction(index: number, patch: Partial<DeductionDraft>) {
    setReview((current) => current ? {
      ...current,
      data: {
        ...current.data,
        deductions: current.data.deductions.map((item, itemIndex) =>
          itemIndex === index ? { ...item, ...patch } : item),
      },
    } : current)
  }

  function updateIncome(index: number, patch: Partial<IncomeDraft>) {
    setReview((current) => current ? {
      ...current,
      data: {
        ...current.data,
        incomes: current.data.incomes.map((item, itemIndex) =>
          itemIndex === index ? { ...item, ...patch } : item),
      },
    } : current)
  }

  /** Move a proposed obligation (and deductions that point at it) to the excluded list, so it can be restored. */
  function removeObligation(index: number) {
    setReview((current) => {
      if (!current) return current
      const item = current.data.proposed_obligations[index]
      const linked = current.data.deductions.filter((d) => d.obligation_id === item.id)
      const moved: Review['excluded'] = [
        {
          item_type: 'obligation',
          reason: '你在確認頁移除了這筆款項，確認時不會建立。',
          candidate_data: compact({
            name: item.name, payee: item.payee ?? '', currency: item.currency, gross_amount: item.gross_amount,
            due_date: item.due_date, allowed_methods: item.allowed_methods.join(','), reference_no: item.reference_no ?? '',
          }),
          source_document_id: item.source_document_ids?.[0] ?? null,
          evidence: item.evidence ?? [],
        },
        ...linked.map((d) => ({
          item_type: 'deduction' as const,
          reason: `原本要從「${item.name}」扣除；該款項已移除，若仍要保留，請重新選擇要扣除的款項。`,
          candidate_data: compact({ amount: d.amount, currency: d.currency, condition: d.condition ?? '' }),
          source_document_id: d.source_document_id ?? null,
          evidence: d.evidence ?? [],
        })),
      ]
      setLinkTargets({}) // indexes shift
      return {
        ...current,
        data: {
          ...current.data,
          proposed_obligations: current.data.proposed_obligations.filter((_, i) => i !== index),
          deductions: current.data.deductions.filter((d) => d.obligation_id !== item.id),
          excluded: [...current.data.excluded, ...moved],
        },
      }
    })
  }

  function restoreExcluded(index: number) {
    setReview((current) => {
      if (!current) return current
      const excluded = current.data.excluded[index]
      const fields = excluded.candidate_data
      const sourceEvidence = excluded.evidence ?? []
      const newData = { ...current.data }
      if (excluded.item_type === 'obligation' && fields.name && fields.currency && fields.gross_amount && fields.due_date) {
        newData.proposed_obligations = [...newData.proposed_obligations, {
          id: crypto.randomUUID(),
          name: fields.name,
          payee: fields.payee || null,
          currency: fields.currency.toUpperCase(),
          gross_amount: fields.gross_amount,
          due_date: fields.due_date,
          // Keeps what the user had when the item was removed on this page; defaults to wire otherwise.
          allowed_methods: (fields.allowed_methods ?? '').split(',').filter((m) => METHOD_CODES.includes(m)).length
            ? (fields.allowed_methods ?? '').split(',').filter((m) => METHOD_CODES.includes(m)) : ['wire'],
          reference_no: fields.reference_no || null,
          source_document_ids: excluded.source_document_id ? [excluded.source_document_id] : [],
          evidence: sourceEvidence,
        }]
      } else if (excluded.item_type === 'deduction' && (fields.obligation_id || linkTargets[index]) && fields.amount && fields.currency) {
        newData.deductions = [...newData.deductions, {
          id: crypto.randomUUID(),
          obligation_id: fields.obligation_id || linkTargets[index],
          amount: fields.amount,
          currency: fields.currency.toUpperCase(),
          condition: fields.condition || null,
          effective_status: 'pending_review',
          source_document_id: excluded.source_document_id ?? null,
          evidence: sourceEvidence,
        }]
      } else if (excluded.item_type === 'income' && fields.name && fields.amount && fields.currency) {
        newData.incomes = [...newData.incomes, {
          id: crypto.randomUUID(),
          name: fields.name,
          amount: fields.amount,
          currency: fields.currency.toUpperCase(),
          expected_date: fields.expected_date || null,
          condition: fields.condition || null,
          status: 'pending_review',
          source_document_id: excluded.source_document_id ?? null,
          evidence: sourceEvidence,
        }]
      } else {
        return current
      }
      newData.excluded = newData.excluded.filter((_, itemIndex) => itemIndex !== index)
      setLinkTargets({}) // indexes shift after removal
      return { ...current, data: newData }
    })
  }

  async function confirmImport() {
    if (!review) return
    setBusy(true)
    setError('')
    try {
      const result = await request<{
        event_id: string | null
        obligations: { id: string }[]
        plan_update?: PlanUpdate
      }>(`/api/v1/documents/${review.data.extraction_id}/confirm`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          expected_revision: review.revision,
          proposed_obligations: review.data.proposed_obligations,
          deductions: review.data.deductions,
          incomes: review.data.incomes,
          excluded: review.data.excluded,
          evidence: review.data.evidence,
        }),
      })
      const planNote = planUpdateMessage(result.data.plan_update)
      setMessage(result.data.event_id
        ? `已確認，款項已加入下方的繳費總覽。${planNote ?? ''}`
        : '已確認；相同來源已存在，未重複建立款項。')
      setReview(null)
      clearFiles()
      onConfirmed?.()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '確認失敗，請重新載入。')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="a-panel" aria-labelledby="document-import-title">
      <h2 id="document-import-title">匯入繳費文件</h2>
      <p className="a-muted">上傳 PDF／JPEG／PNG，AI 會整理成待確認草稿；確認前不會建立款項，檔案內容不會保存。</p>
      <form className="a-form" onSubmit={importDocuments}>
        <div
          className={`a-upload${dragging ? ' is-dragging' : ''}${files.length ? ' has-files' : ''}`}
          onDragOver={(event) => { event.preventDefault(); setDragging(true) }}
          onDragLeave={() => setDragging(false)}
          onDrop={dropFiles}
        >
          {/* The native input stays in the page for keyboard and screen readers; only its look is hidden. */}
          <label className="a-upload-button">
            <svg aria-hidden="true" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor"
              strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M12 16V4M7 9l5-5 5 5M5 20h14" />
            </svg>
            選擇文件
            <input
              ref={fileInput}
              className="a-upload-input"
              type="file"
              accept="application/pdf,image/jpeg,image/png"
              multiple
              onChange={(event) => setFiles(Array.from(event.target.files ?? []))}
            />
          </label>
          <div className="a-upload-info" aria-live="polite">
            {files.length
              ? <ul className="a-upload-files">{files.map((file) => <li key={`${file.name}-${file.size}`}>{file.name}</li>)}</ul>
              : <span>尚未選擇檔案。PDF／JPEG／PNG，可多選，也可以直接拖曳到這裡。</span>}
          </div>
          {files.length > 0 && <button type="button" className="a-upload-clear" onClick={clearFiles}>清除</button>}
        </div>
        {/* Filling any manual field replaces AI extraction, so the manual form stays tucked away. */}
        <details className="a-manual">
          <summary>沒有文件？手動輸入款項</summary>
          <p className="a-muted">填寫任一款項、抵扣或收入欄位時，會以手動內容為準，不再由 AI 辨識上傳的文件。</p>
        <div className="a-fields">
          <label>款項名稱<input value={name} onChange={(event) => setName(event.target.value)} /></label>
          <label>收款方<input value={payee} onChange={(event) => setPayee(event.target.value)} /></label>
          <label>幣別<input value={currency} maxLength={3} onChange={(event) => setCurrency(event.target.value)} /></label>
          <label>金額<input inputMode="decimal" value={amount} onChange={(event) => setAmount(event.target.value)} /></label>
          <label>截止日<input type="date" value={dueDate} onChange={(event) => setDueDate(event.target.value)} /></label>
        </div>
        <div className="a-fields">
          <label>抵扣金額（選填）<input inputMode="decimal" value={deductionAmount} onChange={(event) => setDeductionAmount(event.target.value)} /></label>
          <label>收入名稱（選填）<input value={incomeName} onChange={(event) => setIncomeName(event.target.value)} /></label>
          <label>收入幣別<input value={incomeCurrency} maxLength={3} onChange={(event) => setIncomeCurrency(event.target.value)} /></label>
          <label>收入金額<input inputMode="decimal" value={incomeAmount} onChange={(event) => setIncomeAmount(event.target.value)} /></label>
          <label>預計收入日<input type="date" value={incomeDate} onChange={(event) => setIncomeDate(event.target.value)} /></label>
        </div>
        </details>
        <button className="a-primary" disabled={busy}>{busy ? '處理中…' : '建立待確認草稿'}</button>
      </form>

      {error && <p role="alert" className="a-error">{error}</p>}
      {message && <p role="status" className="a-success">{message}</p>}
      {review && (() => {
        const names = Object.fromEntries((review.data.documents ?? []).map((document) => [document.id, document.filename]))
        const groups = groupByDocument(review.data, names)
        const separated = groups.length > 1

        const renderObligation = (index: number) => {
          const item = review.data.proposed_obligations[index]
          const alsoIn = (item.source_document_ids ?? []).slice(1).map((id) => names[id]).filter(Boolean)
          return <fieldset key={item.id ?? index}>
            <legend>款項 {index + 1}</legend>
            <div className="a-item-actions">
              <button type="button" className="a-remove" onClick={() => removeObligation(index)}>
                移除此款項
              </button>
              <span className="a-muted">AI 抽錯或重複時使用（例如已包含在其他帳單內的費用）。</span>
            </div>
            {alsoIn.length > 0 && <p className="a-muted">這筆款項也出現在：{alsoIn.join('、')}（已合併為一筆）。</p>}
            <label>名稱<input value={item.name} onChange={(event) => updateObligation(index, { name: event.target.value })} /></label>
            <label>收款方<input value={item.payee ?? ''} onChange={(event) => updateObligation(index, { payee: event.target.value })} /></label>
            <label>幣別<input value={item.currency} maxLength={3} onChange={(event) => updateObligation(index, { currency: event.target.value.toUpperCase() })} /></label>
            <label>金額<input inputMode="decimal" value={item.gross_amount} onChange={(event) => updateObligation(index, { gross_amount: event.target.value })} /></label>
            <label>截止日<input type="date" value={item.due_date} onChange={(event) => updateObligation(index, { due_date: event.target.value })} /></label>
            <label>參考編號<input value={item.reference_no ?? ''} onChange={(event) => updateObligation(index, { reference_no: event.target.value || null })} /></label>
            <fieldset>
              <legend>收款方接受的付款方式</legend>
              {PAYMENT_METHODS.map(({ code, label }) => <label className="a-check" key={code}>
                <input type="checkbox" checked={item.allowed_methods.includes(code)} onChange={(event) => updateObligation(index, {
                  allowed_methods: METHOD_CODES.filter((method) => method === code
                    ? event.target.checked : item.allowed_methods.includes(method)),
                })} />{label}</label>)}
              {!item.allowed_methods.length && <p className="a-error">請至少勾選一種付款方式。</p>}
            </fieldset>
            {RECIPIENT_FIELDS.map(({ key, label }) => <label key={key}>{label}
              <input value={item.recipient_details?.[key] ?? ''} onChange={(event) => updateRecipient(index, key, event.target.value)} /></label>)}
            {!RECIPIENT_FIELDS.every(({ key }) => item.recipient_details?.[key]) && <p className="a-muted">
              文件沒有寫明的收款資料請自行輸入；華南模擬匯款草稿需要收款人、銀行代碼、帳號與參考編號。</p>}
            <Sources evidence={item.evidence} names={names} />
          </fieldset>
        }

        const renderDeduction = (index: number) => {
          const item = review.data.deductions[index]
          const target = review.data.proposed_obligations.find((o) => o.id === item.obligation_id)?.name
            ?? existing.find((o) => o.id === item.obligation_id)?.name
          return <fieldset key={item.id ?? index}>
            <legend>抵扣 {index + 1}{target ? `：從「${target}」扣除` : ''}</legend>
            <label>金額<input inputMode="decimal" value={item.amount} onChange={(event) => updateDeduction(index, { amount: event.target.value })} /></label>
            <label>幣別<input value={item.currency} maxLength={3} onChange={(event) => updateDeduction(index, { currency: event.target.value.toUpperCase() })} /></label>
            {item.condition && <p className="a-muted">條件：{item.condition}</p>}
            <label className="a-check a-confirm"><input type="checkbox" checked={item.effective_status === 'confirmed'}
              onChange={(event) => updateDeduction(index, { effective_status: event.target.checked ? 'confirmed' : 'pending_review' })} />
              抵扣已確定生效（勾選後會從應繳金額扣除；條件未達成請勿勾選）</label>
            <Sources evidence={item.evidence} names={names} />
          </fieldset>
        }

        const renderIncome = (index: number) => {
          const item = review.data.incomes[index]
          return <fieldset key={item.id ?? index}>
            <legend>收入 {index + 1}</legend>
            <label>名稱<input value={item.name} onChange={(event) => updateIncome(index, { name: event.target.value })} /></label>
            <label>金額<input inputMode="decimal" value={item.amount} onChange={(event) => updateIncome(index, { amount: event.target.value })} /></label>
            <label>幣別<input value={item.currency} maxLength={3} onChange={(event) => updateIncome(index, { currency: event.target.value.toUpperCase() })} /></label>
            <label>預計日期<input type="date" value={item.expected_date ?? ''} onChange={(event) => updateIncome(index, { expected_date: event.target.value || null })} /></label>
            {item.condition && <p className="a-muted">條件：{item.condition}</p>}
            <label className="a-check"><input type="checkbox" checked={item.status === 'confirmed'}
              onChange={(event) => updateIncome(index, { status: event.target.checked ? 'confirmed' : 'pending_review' })} />
              確認此收入</label>
            <Sources evidence={item.evidence} names={names} />
          </fieldset>
        }

        const renderExcluded = (index: number) => {
          const item = review.data.excluded[index]
          const fields = item.candidate_data
          const kind = EXCLUDED_KIND[item.item_type ?? ''] ?? '項目'
          const amount = fields.gross_amount ?? fields.amount
          const title = fields.name ?? (item.item_type === 'deduction' ? '抵扣' : kind)
          const needsTarget = item.item_type === 'deduction' && !fields.obligation_id
          const complete =
            (item.item_type === 'obligation' && Boolean(fields.name && fields.currency && fields.gross_amount && fields.due_date))
            || (item.item_type === 'deduction' && Boolean(fields.amount && fields.currency))
            || (item.item_type === 'income' && Boolean(fields.name && fields.amount && fields.currency))
          const canRestore = complete && (!needsTarget || Boolean(linkTargets[index]))
          const targets = [
            ...review.data.proposed_obligations.filter((o) => o.id && o.currency === fields.currency)
              .map((o) => ({ id: o.id as string, label: `${o.name}（本次草稿，截止 ${o.due_date}）` })),
            ...existing.filter((o) => o.currency === fields.currency)
              .map((o) => ({ id: o.id, label: `${o.name}（已確認，截止 ${o.due_date}，應繳 ${o.currency} ${formatMoney(o.net_amount)}）` })),
          ]
          return <div className="a-excluded" key={`${item.source_document_id ?? 'manual'}-${index}`}>
            <div className="a-excluded-head">
              <span className="a-tag">{kind}</span>
              <strong>{title}</strong>
              {amount && <span className="a-excluded-amount">{fields.currency ?? ''} {formatMoney(amount)}</span>}
            </div>
            <p className="a-excluded-reason">不列入的原因：{item.reason}</p>
            {fields.condition && <p className="a-muted">條件：{fields.condition}</p>}
            <Sources evidence={item.evidence} names={names} />
            {item.item_type && <details className="a-restore">
              <summary>判斷錯了？把這筆加回草稿</summary>
              {!complete
                ? <p className="a-muted">AI 沒有抽出足夠的資料（例如金額或截止日），無法直接加回；請改用「手動輸入款項」建立。</p>
                : <>
                  <p className="a-muted">
                    {item.item_type === 'deduction'
                      ? '加回後會成為一筆待確認的抵扣；確認匯入時仍要勾選「抵扣已確定生效」，才會從應繳金額扣除。'
                      : `加回後會成為一筆${kind}，確認匯入時才會建立。`}
                  </p>
                  {needsTarget && <label>要從哪一筆款項扣除？
                    <select value={linkTargets[index] ?? ''} onChange={(event) => setLinkTargets({ ...linkTargets, [index]: event.target.value })}>
                      <option value="">請選擇款項</option>
                      {targets.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}
                    </select></label>}
                  {needsTarget && !targets.length && <p className="a-muted">沒有同幣別的款項可以扣除。</p>}
                  <button type="button" className="a-secondary" disabled={!canRestore} onClick={() => restoreExcluded(index)}>
                    加回草稿
                  </button>
                </>}
            </details>}
          </div>
        }

        const renderGroupItems = (group: Group) => <>
          {group.obligations.map(renderObligation)}
          {group.deductions.map(renderDeduction)}
          {group.incomes.map(renderIncome)}
          {group.excluded.length > 0 && <section className="a-excluded-list">
            <h4>不列入的項目（{group.excluded.length}）</h4>
            <p className="a-muted">這些內容不會建立款項、抵扣或收入，只供你核對。若判斷錯了，可以展開把它加回草稿。</p>
            {group.excluded.map(renderExcluded)}
          </section>}
        </>

        return <div className="a-review">
        <h3>確認抽取內容</h3>
        {review.data.validation_errors.map((item) => <p role="alert" className="a-error" key={item}>{item}</p>)}
        {!review.data.proposed_obligations.length && <p>沒有可確認的款項，請補上手動資料後重新匯入。</p>}
        {separated
          ? groups.map((group) => {
            const count = group.obligations.length + group.deductions.length + group.incomes.length
            return <section className="a-doc-group" key={group.key} aria-label={group.title}>
              <header className="a-doc-group-head">
                <svg className="a-doc-icon" aria-hidden="true" viewBox="0 0 24 24" width="18" height="18" fill="none"
                  stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" /><path d="M14 3v5h5" />
                </svg>
                <strong>{group.title}</strong>
                <span className="a-muted">
                  {count ? `${count} 筆待確認` : '沒有抽出款項、抵扣或收入'}
                  {group.excluded.length ? `，${group.excluded.length} 筆不列入` : ''}
                </span>
              </header>
              {renderGroupItems(group)}
            </section>
          })
          : groups.map((group) => <div key={group.key}>{renderGroupItems(group)}</div>)}
        <button disabled={busy || !(
          review.data.proposed_obligations.length || review.data.deductions.length || review.data.incomes.length
        ) || review.data.proposed_obligations.some((item) => !item.allowed_methods.length)} onClick={confirmImport}>
          {busy ? '確認中…' : '確認並加入清單'}
        </button>
      </div>
      })()}
    </section>
  )
}
