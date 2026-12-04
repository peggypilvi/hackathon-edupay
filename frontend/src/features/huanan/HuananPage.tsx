import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { money } from '../funding/api'
import { DraftFlow } from './DraftFlow'
import { FundingZone } from './FundingZone'
import { QuoteDetails, type WireQuote } from './QuoteDetails'
import { ensureSession, type ApiResponse, type DemoSession } from '../../shared/api'

type Obligation = { id: string; name: string; currency: string; net_amount: string; status: string }
type Quote = {
  quote: WireQuote | null
  baseline_delta: string | null
  eligibility: boolean
  valid_until: string | null
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch('/api/v1' + path, init)
  if (!response.ok) throw new Error('無法完成操作，請重試。')
  const payload: ApiResponse<T> = await response.json()
  return payload.data
}

export function HuananPage() {
  const [params] = useSearchParams()
  const wanted = params.get('obligation')
  const [session, setSession] = useState<DemoSession>()
  const [payments, setPayments] = useState<Obligation[]>()
  const [selected, setSelected] = useState('')
  const [quote, setQuote] = useState<Quote>()
  const [attempt, setAttempt] = useState(0)
  const [loadError, setLoadError] = useState(false)
  const [quoteError, setQuoteError] = useState(false)
  const [linkError, setLinkError] = useState(false)
  const [linking, setLinking] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    Promise.all([
      ensureSession(controller.signal),
      request<Obligation[]>('/obligations', { signal: controller.signal }),
    ]).then(([identity, obligations]) => {
      const open = obligations.filter(({ status }) => status !== 'sent' && status !== 'received')
      setSession(identity)
      setPayments(open)
      setSelected(open.find((item) => item.id === wanted)?.id ?? open[0]?.id ?? '')
    }).catch(() => { if (!controller.signal.aborted) setLoadError(true) })
    return () => controller.abort()
  }, [attempt])

  useEffect(() => {
    if (!selected) return
    const controller = new AbortController()
    request<Quote>('/huanan/quotes/' + encodeURIComponent(selected), { signal: controller.signal })
      .then((value) => { if (!controller.signal.aborted) setQuote(value) })
      .catch(() => { if (!controller.signal.aborted) setQuoteError(true) })
    return () => controller.abort()
  }, [selected, session?.customer_status, attempt])

  async function link() {
    setLinking(true)
    setLinkError(false)
    try {
      const identity = await request<DemoSession>('/demo/link-huanan', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ consent: true }),
      })
      setQuote(undefined)
      setQuoteError(false)
      setSession(identity)
    } catch {
      setLinkError(true)
    } finally {
      setLinking(false)
    }
  }

  function retry() {
    setLoadError(false)
    setQuoteError(false)
    setAttempt((value) => value + 1)
  }

  if (loadError) return <div role="alert"><p>無法載入華南金融服務。</p><button onClick={retry}>重試</button></div>
  if (!session || !payments) return <p role="status">正在載入華南金融服務…</p>

  return <div className="panels">
    <section className="panel">
      <h2>模擬帳戶</h2>
      {session.customer_status === 'huanan_linked' ? <p role="status">已連結模擬華南帳戶</p> :
        <><p>訪客可以查看報價。按下連結即同意建立本次示範用的模擬華南帳戶。</p>
          <button disabled={linking} onClick={() => void link()}>{linking ? '連結中…' : '同意並模擬連結'}</button></>}
      {linkError && <p role="alert">連結失敗，請再試一次。</p>}
    </section>
    <section className="panel">
      <h2>模擬匯款報價</h2>
      {payments.length === 0 ? <p>目前沒有可報價的款項。<Link to="/payments">前往繳費管理</Link></p> : <>
        <label>繳費款項{' '}
          <select value={selected} onChange={(event) => { setQuote(undefined); setQuoteError(false); setSelected(event.target.value) }}>
            {payments.map((item) => <option key={item.id} value={item.id}>{item.name} · {item.currency} {item.net_amount}</option>)}
          </select>
        </label>
        {quoteError ? <div role="alert"><p>無法取得報價。</p><button onClick={retry}>重試</button></div> :
          !quote ? <p role="status">正在取得報價…</p> : <div aria-live="polite">
            {quote.quote?.eligible && quote.quote.cost_twd !== null ? <QuoteDetails quote={quote.quote} /> :
              <p>{quote.quote?.reason ?? '目前沒有適用的模擬華南報價。'}</p>}
            {quote.baseline_delta !== null && <p>與未套優惠的最低方案相比：{money(quote.baseline_delta, 'TWD')}</p>}
            {quote.quote && quote.valid_until && <p>有效期限 {new Date(quote.valid_until).toLocaleString('zh-TW', { timeZone: 'Asia/Taipei' })}（台灣時間）</p>}
            {quote.quote?.eligible && <p>{quote.eligibility ? '符合模擬報價資格' : '連結模擬華南帳戶後可取得使用資格'}</p>}
          </div>}
      </>}
    </section>
    <DraftFlow key={selected} obligationId={selected} linked={session.customer_status === 'huanan_linked'} />
    {session.customer_status === 'huanan_linked' && <FundingZone />}
  </div>
}
