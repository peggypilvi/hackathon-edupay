import { useEffect, useState } from 'react'
import { NavLink, Outlet } from 'react-router-dom'
import { ensureSession } from '../shared/api'
import logo from '../assets/paypilot-logo.webp'

export const views = [
  { path: 'dashboard', title: '總覽', summary: '查看付款時程、已準備的資金和參考匯率。' },
  { path: 'payments', title: '繳費管理', summary: '查看示範款項與繳費期限。' },
  { path: 'funding', title: '資金與現金流', summary: '連結帳戶、看既有外幣能付掉多少，以及未來 12 個月台幣夠不夠。' },
  { path: 'comparison', title: '付款方案', summary: '比較電匯、信用卡等方式的完整台幣成本、到帳日與最晚付款日。' },
  { path: 'fx', title: '智慧換匯', summary: '看匯率歷史區間，依風險偏好產生在最晚安全日前完成的分批換匯時程。' },
  { path: 'notifications', title: 'AI 通知', summary: '文件、匯率或資金變動後，Agent 重新規劃的舊值、新值與建議行動。' },
  { path: 'huanan', title: '華南金融服務', summary: '模擬報價、帳戶連結及交易確認的整合入口。' },
] as const

type SessionState = 'loading' | 'ready' | 'error'

export function AppShell() {
  const [session, setSession] = useState<SessionState>('loading')
  const [attempt, setAttempt] = useState(0)

  // 進工作區先取得模擬 session cookie，各模組 API 才知道是哪位使用者
  useEffect(() => {
    const controller = new AbortController()
    ensureSession(controller.signal)
      .then(() => setSession('ready'))
      .catch(() => { if (!controller.signal.aborted) setSession('error') })
    return () => controller.abort()
  }, [attempt])

  return (
    <div className="app-shell">
      <header className="site-header">
        <div className="site-header-inner">
          <NavLink to="/" className="brand"><img className="brand-logo" src={logo} alt="" width={40} height={40} />PayPilot AI<small>海外繳費</small></NavLink>
          <nav className="main-nav" aria-label="工作區">
            {views.map((view) => <NavLink key={view.path} to={view.path}>{view.title}</NavLink>)}
          </nav>
        </div>
      </header>
      <main>
        {session === 'ready' && <Outlet />}
        {session === 'loading' && <p role="status">正在建立示範工作階段…</p>}
        {session === 'error' && <div role="alert"><p>無法建立示範工作階段，請確認 API 與資料庫已啟動。</p>
          <button onClick={() => { setSession('loading'); setAttempt(attempt + 1) }}>重試</button></div>}
      </main>
      <footer className="site-footer"><div>PayPilot AI 黑客松原型 · 銀行帳戶、匯率、優惠與交易皆為模擬資料，不代表真實金融服務。</div></footer>
    </div>
  )
}
