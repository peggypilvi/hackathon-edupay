import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, money } from '../funding/api'
import './funding-zone.css'

type FundingZoneData = {
  connection_active: boolean
  payments: {
    obligation_id: string
    name: string
    currency: string
    required: string
    allocated: string
    gap: string
  }[]
}

export function FundingZone() {
  const [zone, setZone] = useState<FundingZoneData>()
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    let timer: number

    async function refresh() {
      try {
        if (document.visibilityState === 'visible') {
          const { data } = await api<FundingZoneData>('/huanan/funding-zone', { signal: controller.signal })
          if (controller.signal.aborted) return
          setZone(data)
          setFailed(false)
        }
      } catch {
        if (!controller.signal.aborted) setFailed(true)
      } finally {
        if (!controller.signal.aborted) timer = window.setTimeout(() => void refresh(), 15_000)
      }
    }

    void refresh()
    return () => {
      controller.abort()
      window.clearTimeout(timer)
    }
  }, [])

  return <section className="panel huanan-funding-zone" aria-labelledby="huanan-funding-zone-title">
    <h2 id="huanan-funding-zone-title">華南繳費資金專區</h2>
    <p>以模擬華南帳戶的同幣別存款試算可配置金額，帳戶餘額不會變動。</p>
    {failed && <p role="alert">暫時無法取得最新配置，系統會自動重試。</p>}
    {!failed && !zone && <p role="status">正在載入資金配置…</p>}
    {zone && (!zone.connection_active ? <p>華南模擬帳戶的授權已失效。<Link to="/funding">管理帳戶連結</Link></p>
      : zone.payments.length === 0 ? <p>目前沒有待繳款項。<Link to="/payments">前往繳費管理</Link></p>
        : <ul className="huanan-funding-payments">
          {zone.payments.map((payment) => <li key={payment.obligation_id}>
            <h3>{payment.name}</h3>
            <dl className="huanan-draft-details">
              <div className="huanan-draft-amount"><dt>應繳金額</dt><dd>{money(payment.required, payment.currency)}</dd></div>
              <div><dt>華南存款可配置</dt><dd>{money(payment.allocated, payment.currency)}</dd></div>
              <div><dt>尚缺金額</dt><dd>{money(payment.gap, payment.currency)}</dd></div>
            </dl>
          </li>)}
        </ul>)}
  </section>
}
