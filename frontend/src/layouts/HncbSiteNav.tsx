import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Brand, LoginButton } from './AppShell'

/*
 * 首頁用：模擬「PayPilot AI 放在華南官網『個人金融 › 各類服務』裡」的樣子。
 * 官網選單只是示意（不連到真實華南網站）；只有 PayPilot 與網銀登入（模擬流程）可以點。
 */

const mainMenu = ['網站導覽', '個人金融', '財富管理', '信用卡', '企業金融', '關於華南', '服務據點']
const subMenu = ['線上申請', '消費貸款', '數位金融', '信託專區', '存款/外匯']
const serviceColumns: { title: string; items: string[] }[] = [
  { title: '不動產資訊', items: ['法拍屋', '吉屋出租'] },
  { title: '公告事項', items: ['公告訊息', '定型化契約專區', '人才招募'] },
  { title: '其他服務', items: ['債務協商專區', '保管箱租賃服務', '會議中心出租', '防詐專區', 'CRS及FATCA法案專區', '電子表單'] },
]
const demoNote = '示意選單，未連到華南官網'
const SERVICE_NAME = 'PayPilot AI 繳費規劃'

function CrumbSep() {
  return <svg className="hncb-crumb-sep" viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" fill="none"
    stroke="currentColor" strokeWidth="2"><path d="m9 6 6 6-6 6" /></svg>
}

function Chevron({ up = false }: { up?: boolean }) {
  return <svg className="hncb-chevron" viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none"
    stroke="currentColor" strokeWidth="2.2"><path d={up ? 'm6 15 6-6 6 6' : 'm6 9 6 6 6-6'} /></svg>
}

export function HncbSiteNav() {
  const [open, setOpen] = useState(false)
  const panelRef = useRef<HTMLDivElement>(null)

  // 點選單外面或按 Esc 關閉
  useEffect(() => {
    if (!open) return
    const onClick = (event: MouseEvent) => {
      if (panelRef.current && !panelRef.current.contains(event.target as Node)) setOpen(false)
    }
    const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape') setOpen(false) }
    document.addEventListener('mousedown', onClick)
    document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('mousedown', onClick); document.removeEventListener('keydown', onKey) }
  }, [open])

  return <div className="hncb-site">
    <header className="hncb-top">
      <Brand />
      <nav className="hncb-main" aria-label="華南官網主選單（示意）">
        <span className="hncb-dots" aria-hidden="true">:::</span>
        {mainMenu.map((item) => <span key={item} title={demoNote}
          className={item === '個人金融' ? 'active' : undefined}>{item}</span>)}
        <span className="hncb-en" title={demoNote}>EN</span>
      </nav>
      <LoginButton />
    </header>

    <div className="hncb-sub-wrap" ref={panelRef}>
      <nav className="hncb-sub" aria-label="個人金融子選單（示意）">
        {subMenu.map((item) => <span key={item} title={demoNote}>{item}<Chevron /></span>)}
        <button type="button" className="hncb-sub-active" aria-expanded={open} aria-controls="hncb-services"
          onClick={() => setOpen(!open)}>各類服務<Chevron up={open} /></button>
      </nav>
      {open && <div className="hncb-panel" id="hncb-services">
        {serviceColumns.map((column) => <section key={column.title}>
          <h3>{column.title}</h3>
          <ul>
            {column.items.map((item) => <li key={item}><span title={demoNote}>{item}</span></li>)}
            {column.title === '其他服務' && <li>
              <Link className="hncb-panel-new" to="/dashboard" onClick={() => setOpen(false)}>
                {SERVICE_NAME}<span>NEW</span>
              </Link>
            </li>}
          </ul>
        </section>)}
      </div>}
    </div>

    <p className="hncb-page-title">{SERVICE_NAME}</p>
    <nav className="hncb-crumb" aria-label="目前位置">
      <span className="hncb-crumb-home"><svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" fill="none"
        stroke="currentColor" strokeWidth="1.8"><path d="M3.5 11 12 4l8.5 7" /><path d="M6 9.5V20h12V9.5" /><path d="M10 20v-5h4v5" /></svg>首頁</span>
      <CrumbSep /><span>個人金融</span>
      <CrumbSep /><span>各類服務</span>
      <CrumbSep /><strong aria-current="page">{SERVICE_NAME}</strong>
    </nav>
  </div>
}
