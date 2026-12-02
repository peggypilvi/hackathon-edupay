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
                PayPilot AI 海外繳費規劃<span>NEW</span>
              </Link>
            </li>}
          </ul>
        </section>)}
      </div>}
    </div>

    <p className="hncb-crumb"><span>首頁</span>›<span>個人金融</span>›<span>各類服務</span>›<strong>PayPilot AI 海外繳費規劃</strong></p>
  </div>
}
