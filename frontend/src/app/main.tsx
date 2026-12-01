import { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Link, Route, Routes } from 'react-router-dom'
import { AppShell, views } from '../layouts/AppShell'
import { DocumentImport } from '../features/documents/DocumentImport'
import { PaymentsPage } from '../features/payments/PaymentsPage'
import { FundingPage } from '../features/funding/FundingPage'
import { HuananPage } from '../features/huanan/HuananPage'
import { ComparisonPage } from '../features/optimizer/ComparisonPage'
import { FxPage } from '../features/fx/FxPage'
import { NotificationsPage } from '../features/agent/NotificationsPage'
import { getDemo, type Demo } from '../shared/api'
import './styles.css'

type View = typeof views[number]
type DemoState = { status: 'loading' | 'error' } | { status: 'ready'; data: Demo }

function PaymentList({ items }: { items: Demo['obligations'] }) {
  if (!items.length) return <p>目前沒有款項。</p>
  return <ul className="records">{items.map((item) => (
    <li key={item.id}><div><strong>{item.name}</strong><small>截止日 {item.due_date}</small></div>
      <div className="amount"><strong>{item.currency} {item.gross_amount}</strong><small>原始金額</small></div></li>
  ))}</ul>
}

function AccountList({ items }: { items: Demo['accounts'] }) {
  if (!items.length) return <p>目前沒有帳戶。</p>
  return <ul className="records">{items.map((item) => (
    <li key={item.id}><strong>{item.bank_code}</strong><strong>{item.currency} {item.available_amount}</strong></li>
  ))}</ul>
}

function RateList({ items }: { items: Demo['rates'] }) {
  if (!items.length) return <p>目前沒有參考匯率。</p>
  return <ul className="records">{items.map((item) => (
    <li key={item.currency}><div><strong>{item.currency} / TWD</strong><small>{item.as_of}</small></div>
      <strong>{item.ask}</strong></li>
  ))}</ul>
}

function Panel({ title, children }: { title: string; children: React.ReactNode }) {
  return <section className="panel"><h2>{title}</h2>{children}</section>
}

function FixturePage({ view }: { view: View }) {
  const [state, setState] = useState<DemoState>({ status: 'loading' })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    getDemo(controller.signal)
      .then((data) => setState({ status: 'ready', data }))
      .catch(() => { if (!controller.signal.aborted) setState({ status: 'error' }) })
    return () => controller.abort()
  }, [attempt])

  if (state.status === 'loading') return <p role="status">正在載入示範資料…</p>
  if (state.status !== 'ready') return <div role="alert"><p>無法載入示範資料，請確認 API 已啟動。</p>
    <button onClick={() => { setState({ status: 'loading' }); setAttempt(attempt + 1) }}>重新載入</button></div>

  const { data } = state
  return <div className="panels">
    {(view.path === 'dashboard' || view.path === 'payments') &&
      <Panel title="付款時程"><PaymentList items={data.obligations} /></Panel>}
    {(view.path === 'dashboard' || view.path === 'funding') &&
      <Panel title="可用資金"><AccountList items={data.accounts} /></Panel>}
    {(view.path === 'dashboard' || view.path === 'fx') &&
      <Panel title="參考匯率"><RateList items={data.rates} /></Panel>}
  </div>
}

function WorkspacePage({ view }: { view: View }) {
  if (view.path === 'payments') return <><h1>{view.title}</h1><p className="intro">{view.summary}</p>
    <PaymentsWorkspace />
  </>
  if (view.path === 'funding') return <><h1>{view.title}</h1><p className="intro">{view.summary}</p>
    <FundingPage />
  </>
  if (view.path === 'comparison') return <><h1>{view.title}</h1><p className="intro">{view.summary}</p>
    <ComparisonPage />
  </>
  if (view.path === 'fx') return <><h1>{view.title}</h1><p className="intro">{view.summary}</p>
    <FxPage />
  </>
  if (view.path === 'notifications') return <><h1>{view.title}</h1><p className="intro">{view.summary}</p>
    <NotificationsPage />
  </>
  if (view.path === 'huanan') return <><h1>{view.title}</h1><HuananPage /></>
  const fixtureViews = ['dashboard']
  return <><h1>{view.title}</h1><p className="intro">{view.summary}</p>
    {fixtureViews.includes(view.path) ? <FixturePage view={view} /> :
      <Panel title="待串接"><p>本頁已保留介面入口，功能由模組負責人接續開發。</p></Panel>}
  </>
}

function PaymentsWorkspace() {
  const [refreshKey, setRefreshKey] = useState(0)
  return <>
    <DocumentImport onConfirmed={() => setRefreshKey((current) => current + 1)} />
    <PaymentsPage refreshKey={refreshKey} />
  </>
}

function Landing() {
  return <main className="landing">
    <div className="brand"><span className="brand-mark">E</span>EduPay AI</div>
    <h1>海外繳費規劃</h1>
    <p>在同一個工作區整理繳費文件、比較付款方式與規劃換匯。不需華南帳戶即可進入示範。</p>
    <Link className="button" to="/dashboard">開始規劃海外繳費</Link>
  </main>
}

createRoot(document.getElementById('root')!).render(
  <BrowserRouter><Routes>
    <Route index element={<Landing />} />
    <Route element={<AppShell />}>
      {views.map((view) => <Route key={view.path} path={view.path} element={<WorkspacePage view={view} />} />)}
      <Route path="*" element={<><h1>找不到頁面</h1><Link to="/dashboard">回到總覽</Link></>} />
    </Route>
  </Routes></BrowserRouter>,
)
