import { useState, type FormEvent } from 'react'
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

type Review = {
  extraction_id: string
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
          allowed_methods: ['wire'],
          source_document_ids: excluded.source_document_id ? [excluded.source_document_id] : [],
          evidence: sourceEvidence,
        }]
      } else if (excluded.item_type === 'deduction' && fields.obligation_id && fields.amount && fields.currency) {
        newData.deductions = [...newData.deductions, {
          id: crypto.randomUUID(),
          obligation_id: fields.obligation_id,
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
      setMessage(result.data.event_id
        ? `已確認並建立更新事件 ${result.data.event_id}，等待規劃服務處理。`
        : '已確認；相同來源已存在，未重複建立款項。')
      setReview(null)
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
      <p className="a-muted">PDF／JPEG／PNG 或手動輸入。確認前不會建立款項；檔案內容不會保存。</p>
      <form className="a-form" onSubmit={importDocuments}>
        <label>文件
          <input
            type="file"
            accept="application/pdf,image/jpeg,image/png"
            multiple
            onChange={(event) => setFiles(Array.from(event.target.files ?? []))}
          />
        </label>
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
        <button disabled={busy}>{busy ? '處理中…' : '建立待確認草稿'}</button>
      </form>

      {error && <p role="alert" className="a-error">{error}</p>}
      {message && <p role="status" className="a-success">{message}</p>}
      {review && <div className="a-review">
        <h3>確認抽取內容</h3>
        {review.data.validation_errors.map((item) => <p role="alert" className="a-error" key={item}>{item}</p>)}
        {!review.data.proposed_obligations.length && <p>沒有可確認的款項，請補上手動資料後重新匯入。</p>}
        {review.data.proposed_obligations.map((item, index) => <fieldset key={item.id ?? index}>
          <legend>款項 {index + 1}</legend>
          <label>名稱<input value={item.name} onChange={(event) => updateObligation(index, { name: event.target.value })} /></label>
          <label>收款方<input value={item.payee ?? ''} onChange={(event) => updateObligation(index, { payee: event.target.value })} /></label>
          <label>幣別<input value={item.currency} maxLength={3} onChange={(event) => updateObligation(index, { currency: event.target.value.toUpperCase() })} /></label>
          <label>金額<input inputMode="decimal" value={item.gross_amount} onChange={(event) => updateObligation(index, { gross_amount: event.target.value })} /></label>
          <label>截止日<input type="date" value={item.due_date} onChange={(event) => updateObligation(index, { due_date: event.target.value })} /></label>
          {item.evidence?.map((evidence, evidenceIndex) => <p className="a-muted" key={evidenceIndex}>
            來源 {evidence.document_id ?? '手動輸入'}{evidence.page_number ? `，第 ${evidence.page_number} 頁` : ''}
            {evidence.quote ? `：「${evidence.quote}」` : ''}
          </p>)}
        </fieldset>)}
        {review.data.deductions.map((item, index) => <fieldset key={item.id ?? index}>
          <legend>抵扣 {index + 1}</legend>
          <label>金額<input inputMode="decimal" value={item.amount} onChange={(event) => updateDeduction(index, { amount: event.target.value })} /></label>
          <label>幣別<input value={item.currency} maxLength={3} onChange={(event) => updateDeduction(index, { currency: event.target.value.toUpperCase() })} /></label>
          <label className="a-check"><input type="checkbox" checked={item.effective_status === 'confirmed'}
            onChange={(event) => updateDeduction(index, { effective_status: event.target.checked ? 'confirmed' : 'pending_review' })} />
            確認此抵扣</label>
        </fieldset>)}
        {review.data.incomes.map((item, index) => <fieldset key={item.id ?? index}>
          <legend>收入 {index + 1}</legend>
          <label>名稱<input value={item.name} onChange={(event) => updateIncome(index, { name: event.target.value })} /></label>
          <label>金額<input inputMode="decimal" value={item.amount} onChange={(event) => updateIncome(index, { amount: event.target.value })} /></label>
          <label>幣別<input value={item.currency} maxLength={3} onChange={(event) => updateIncome(index, { currency: event.target.value.toUpperCase() })} /></label>
          <label>預計日期<input type="date" value={item.expected_date ?? ''} onChange={(event) => updateIncome(index, { expected_date: event.target.value || null })} /></label>
          <label className="a-check"><input type="checkbox" checked={item.status === 'confirmed'}
            onChange={(event) => updateIncome(index, { status: event.target.checked ? 'confirmed' : 'pending_review' })} />
            確認此收入</label>
        </fieldset>)}
        {review.data.excluded.map((item, index) => {
          const fields = item.candidate_data
          const canRestore =
            (item.item_type === 'obligation' && Boolean(fields.name && fields.currency && fields.gross_amount && fields.due_date))
            || (item.item_type === 'deduction' && Boolean(fields.obligation_id && fields.amount && fields.currency))
            || (item.item_type === 'income' && Boolean(fields.name && fields.amount && fields.currency))
          return <div className="a-excluded" key={`${item.source_document_id ?? 'manual'}-${index}`}>
            <strong>已排除：{item.reason}</strong>
            {item.evidence?.map((evidence, evidenceIndex) => <p className="a-muted" key={evidenceIndex}>
              {evidence.page_number ? `第 ${evidence.page_number} 頁` : ''}{evidence.quote ? `「${evidence.quote}」` : ''}
            </p>)}
            <button type="button" className="a-secondary" disabled={!canRestore} onClick={() => restoreExcluded(index)}>
              推翻排除並加入草稿
            </button>
          </div>
        })}
        <button disabled={busy || !(
          review.data.proposed_obligations.length || review.data.deductions.length || review.data.incomes.length
        )} onClick={confirmImport}>
          {busy ? '確認中…' : '確認並加入繳費清單'}
        </button>
      </div>}
    </section>
  )
}
