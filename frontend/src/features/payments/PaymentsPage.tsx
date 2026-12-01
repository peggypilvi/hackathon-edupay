import { useEffect, useState } from 'react'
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
  source_evidence: Evidence[]
  status: Status
  revision: number
}

type Income = {
  id: string
  name: string
  currency: string
  amount: string
  expected_date: string | null
  status: 'pending_review' | 'confirmed'
  source_evidence: Evidence[]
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
  const [error, setError] = useState('')

  async function load() {
    setState('loading')
    setError('')
    try {
      const [obligationData, incomeData] = await Promise.all([
        getData<Obligation[]>('/api/v1/obligations'),
        getData<Income[]>('/api/v1/incomes'),
      ])
      setObligations(obligationData.data)
      setIncomes(incomeData.data)
      setState('ready')
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '無法載入繳費資料。')
      setState('error')
    }
  }

  useEffect(() => { void load() }, [refreshKey])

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
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '狀態更新失敗。')
    }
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
        {!obligations.length
          ? <p>目前沒有已確認的款項。</p>
          : <ul className="a-records">{obligations.map((item) => <li key={item.id}>
            <div className="a-record-title">
              <strong>{item.name}</strong>
              <span>{item.payee ?? '收款方未提供'} · 截止 {item.due_date}</span>
              <span>最晚匯出 {item.latest_send_date}</span>
              {item.source_evidence.map((evidence, index) => <span className="a-evidence" key={index}>
                來源 {evidence.document_id ?? '手動輸入'}{evidence.page_number ? ` · 第 ${evidence.page_number} 頁` : ''}
                {evidence.quote ? ` · ${evidence.quote}` : ''}
              </span>)}
            </div>
            <div className="a-record-amount">
              <strong>{item.currency} {item.net_amount}</strong>
              <span>原始 {item.currency} {item.gross_amount}</span>
              <label>手動狀態
                <select value={item.status} onChange={(event) => {
                  if (isStatus(event.target.value)) void changeStatus(item, event.target.value)
                }}>
                  {Object.entries(statusNames).map(([value, label]) =>
                    <option key={value} value={value}>{label}</option>)}
                </select>
              </label>
            </div>
          </li>)}</ul>}
        <h3>收入</h3>
        {!incomes.length
          ? <p>目前沒有收入資料。</p>
          : <ul className="a-income-list">{incomes.map((item) => <li key={item.id}>
            <div className="a-income-details">
              <span>{item.name} · {item.expected_date ?? '日期未定'} · {item.status === 'confirmed' ? '已確認' : '待確認'}</span>
              {item.source_evidence.map((evidence, index) => <span className="a-evidence" key={index}>
                來源 {evidence.document_id ?? '手動輸入'}{evidence.page_number ? ` · 第 ${evidence.page_number} 頁` : ''}
                {evidence.quote ? ` · ${evidence.quote}` : ''}
              </span>)}
            </div>
            <strong>{item.currency} {item.amount}</strong>
          </li>)}</ul>}
      </>}
    </section>
  )
}
