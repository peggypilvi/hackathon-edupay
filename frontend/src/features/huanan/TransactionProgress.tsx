import { useEffect, useState } from 'react'
import { api, money } from '../funding/api'

type Progress = {
  id: string
  payment_reference: string
  amount: string
  currency: string
  receipt_status: 'pending' | 'received' | 'needs_review'
}

const receiptLabels = {
  pending: '待確認收款',
  received: '已確認收款',
  needs_review: '款項資料有異動，待核對',
}

export function TransactionProgress({ confirmed }: { confirmed: boolean }) {
  const [transactions, setTransactions] = useState<Progress[]>()
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    async function refresh() {
      try {
        const { data } = await api<Progress[]>('/huanan/transactions', { signal: controller.signal })
        if (controller.signal.aborted) return
        setTransactions(data)
        setFailed(false)
      } catch {
        if (!controller.signal.aborted) setFailed(true)
      }
    }
    void refresh()
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') void refresh()
    }, 15_000)
    return () => {
      controller.abort()
      window.clearInterval(timer)
    }
  }, [confirmed])

  return <section className="panel huanan-draft" aria-labelledby="huanan-progress-title">
    <div className="huanan-draft-heading"><h2 id="huanan-progress-title">匯款進度</h2><span>模擬交易</span></div>
    {failed && <p role="alert">暫時無法同步，系統會自動重試。</p>}
    {!failed && !transactions && <p role="status">同步中…</p>}
    {!failed && transactions?.length === 0 && <p>目前沒有已確認的模擬匯款。</p>}
    {transactions?.map((item) => <dl className="huanan-draft-details" key={item.id}>
      <div className="huanan-draft-amount"><dt>匯款金額</dt><dd>{money(item.amount, item.currency)}</dd></div>
      <div><dt>付款參考編號</dt><dd>{item.payment_reference}</dd></div>
      <div><dt>匯出進度</dt><dd>已模擬匯出</dd></div>
      <div><dt>收款進度</dt><dd>{receiptLabels[item.receipt_status]}</dd></div>
    </dl>)}
  </section>
}
