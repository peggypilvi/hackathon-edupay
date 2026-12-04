import { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Link, Route, Routes } from 'react-router-dom'
import { AppShell, views } from '../layouts/AppShell'
import { HncbSiteNav } from '../layouts/HncbSiteNav'
import { DocumentImport } from '../features/documents/DocumentImport'
import { PaymentsPage } from '../features/payments/PaymentsPage'
import { FundingPage } from '../features/funding/FundingPage'
import { HuananPage } from '../features/huanan/HuananPage'
import { ComparisonPage } from '../features/optimizer/ComparisonPage'
import { FxPage } from '../features/fx/FxPage'
import { NotificationsPage } from '../features/agent/NotificationsPage'
import { getDemo, type Demo } from '../shared/api'
import dashboardIcon from '../assets/icons/dashboard.webp'
import paymentsIcon from '../assets/icons/payments.webp'
import fundingIcon from '../assets/icons/funding.webp'
import comparisonIcon from '../assets/icons/comparison.webp'
import fxIcon from '../assets/icons/fx.webp'
import notificationsIcon from '../assets/icons/notifications.webp'
import huananIcon from '../assets/icons/huanan.webp'
import paypilotIcon from '../assets/paypilot-icon.webp'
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
    {import.meta.env.VITE_DEMO_DOCUMENT_REPLAY === 'true' && <p className="intro">
      隔離 Demo 使用合成 PDF 的固定抽取結果。請上傳專案原始樣本 01–06、07 或 11–16，其他文件可手動輸入。
    </p>}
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

// 首頁卡片：標題直接用導覽列的頁面名稱（views），每頁一個圖示與一句介紹
const featureCopy: Record<View['path'], { icon: string; text: string }> = {
  dashboard: { icon: dashboardIcon, text: '一眼看到付款時程、已備妥的資金與參考匯率。' },
  payments: { icon: paymentsIcon, text: 'AI 整理錄取通知、帳單與獎學金文件，建立繳費時間軸並追蹤付款狀態。' },
  funding: { icon: fundingIcon, text: '整合多家銀行的台幣與外幣，先用既有外幣，預警未來 12 個月的資金缺口。' },
  comparison: { icon: comparisonIcon, text: '電匯、信用卡、第三方支付的完整台幣成本與到帳時間，一次看清楚。' },
  fx: { icon: fxIcon, text: '不只是到價通知：依付款期限、匯率波動與風險偏好安排分批換匯，在期限前穩穩備好外幣。' },
  notifications: { icon: notificationsIcon, text: '新帳單、獎學金或匯率一有變動，AI Agent 主動更新計畫，告訴你哪裡變了、下一步做什麼。' },
  huanan: { icon: huananIcon, text: '不是華南客戶也能先看專屬報價；連結帳戶後，換匯與匯款草稿一站完成（模擬）。' },
}

function Landing() {
  return <div className="landing-page">
    <HncbSiteNav />
    <section className="hero"><div className="hero-inner">
      <h1 className="hero-title"><span className="hero-wordmark">PayPilot AI</span>
        <img className="hero-icon" src={paypilotIcon} alt="" width={160} height={160} /></h1>
      <p>要付多少、何時付、怎麼付、用哪個帳戶付，一個工作區整理繳費文件、比較付款方式並規劃換匯。</p>
      <Link className="button" to="/dashboard">立即開始規劃</Link>
    </div></section>
    <section className="features" aria-label="主要功能">
      {views.map((view) => <Link className="feature" key={view.path} to={`/${view.path}`}>
        <img className="feature-icon" src={featureCopy[view.path].icon} alt="" width={64} height={64} />
        <h2>{view.title}</h2><p>{featureCopy[view.path].text}</p>
      </Link>)}
    </section>
    <footer className="site-footer"><div>PayPilot AI 黑客松原型 · 銀行帳戶、匯率、優惠與交易皆為模擬資料，不代表真實金融服務。</div></footer>
  </div>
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
