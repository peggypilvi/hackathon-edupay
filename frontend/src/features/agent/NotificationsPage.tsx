import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  errorText, eventNames, getNotifications, getRuns, localTime, markRead, processPending, toolNames,
  type AgentRun, type AppNotification,
} from '../fx/api'
import '../fx/fx.css'

type Load<T> = { status: 'loading' } | { status: 'error'; message: string } | { status: 'ready'; data: T }
type Data = { notifications: AppNotification[]; runs: AgentRun[] }

function NotificationCard({ item, onRead }: { item: AppNotification; onRead: (id: string) => void }) {
  const unread = !item.read_at
  return <li className={`c-note-card${unread ? ' c-unread' : ''}${item.severity === 'warning' ? ' c-warn' : ''}`}>
    <div className="c-head">
      <div><strong>{item.title}</strong>
        <small>{eventNames[item.type] ?? item.type} · {localTime(item.created_at)} · 款項版本 {item.revision}</small></div>
      {unread ? <button type="button" className="c-link" onClick={() => onRead(item.id)}>標為已讀</button>
        : <span className="c-muted c-small">已讀</span>}
    </div>
    {item.changes.length > 0 ? <div className="c-table-wrap"><table className="c-table c-diff">
      <thead><tr><th>項目</th><th>舊值</th><th>新值</th></tr></thead>
      <tbody>{item.changes.map((c) => <tr key={c.label}><td>{c.label}</td><td>{c.old ?? '—'}</td>
        <td><strong>{c.new ?? '—'}</strong></td></tr>)}</tbody>
    </table></div> : <div className="c-diff-text">
      <p><span className="c-muted">之前：</span>{item.old_summary}</p>
      <p><span className="c-muted">現在：</span><strong>{item.new_summary}</strong></p>
    </div>}
    <p className="c-action">建議行動：{item.action}</p>
    {item.explanation && <p className="c-muted">{item.explanation}</p>}
  </li>
}

function RunList({ runs }: { runs: AgentRun[] }) {
  if (!runs.length) return <p className="c-muted">還沒有 Agent 執行紀錄。</p>
  return <ul className="c-runs">{runs.map((run) => <li key={run.id}>
    <div className="c-head"><strong>{eventNames[run.event_type] ?? run.event_type}</strong>
      <span className={`c-tag ${run.status === 'failed' ? 'c-tag-warn' : ''}`}>
        {run.status === 'completed' ? '完成' : run.status === 'failed' ? `失敗（${run.error_code}）` : '執行中'}</span></div>
    <small>{localTime(run.created_at)} · 第 {run.attempts} 次 · 規劃器 {run.reasoner}</small>
    {run.tool_names.length > 0 && <ol className="c-tools">{run.tool_names.map((name) =>
      <li key={name}>{toolNames[name] ?? name}</li>)}</ol>}
  </li>)}</ul>
}

export function NotificationsPage() {
  const [state, setState] = useState<Load<Data>>({ status: 'loading' })
  const [banner, setBanner] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const load = useCallback(async (withPending: boolean) => {
    setState({ status: 'loading' })
    try {
      if (withPending) {
        // 主動處理 A 尚未處理（或之前失敗）的文件事件
        const done = (await processPending()).data
        const ok = done.filter((d) => d.status === 'completed').length
        const failed = done.filter((d) => d.status === 'failed').length
        if (ok || failed) setBanner([ok && `已依 ${ok} 份新文件重新規劃`, failed && `${failed} 個事件失敗，可再試一次`]
          .filter(Boolean).join('；'))
      }
      const [n, r] = await Promise.all([getNotifications(), getRuns()])
      setState({ status: 'ready', data: { notifications: n.data, runs: r.data } })
    } catch (e) { setState({ status: 'error', message: errorText(e) }) }
  }, [])
  useEffect(() => { load(true) }, [load])

  async function read(id: string) {
    try {
      const r = await markRead(id)
      setState((s) => s.status === 'ready' ? { status: 'ready', data: { ...s.data,
        notifications: s.data.notifications.map((n) => n.id === id ? r.data : n) } } : s)
    } catch (e) { setBanner(errorText(e)) }
  }

  async function retry() {
    setBusy(true); setBanner(null)
    await load(true)
    setBusy(false)
  }

  return <div className="c-page">
    {banner && <p role="status" className="c-banner c-banner-ok">{banner}</p>}
    <section className="c-panel">
      <div className="c-head"><h2>通知</h2>
        <button type="button" className="c-secondary" disabled={busy} onClick={retry}>
          {busy ? '檢查中…' : '檢查新事件'}</button></div>
      {state.status === 'loading' && <p role="status">正在載入通知…</p>}
      {state.status === 'error' && <div role="alert" className="c-error"><p>{state.message}</p>
        <button type="button" className="c-secondary" onClick={() => load(false)}>重新載入</button></div>}
      {state.status === 'ready' && state.data.notifications.length === 0 && <p className="c-muted">
        目前沒有通知。到 <Link to="/payments">繳費管理</Link> 確認文件，或在 <Link to="/fx">智慧換匯</Link> 模擬匯率變動，
        Agent 會重新規劃並在這裡列出舊值、新值與建議行動。</p>}
      {state.status === 'ready' && state.data.notifications.length > 0 &&
        <ul className="c-notes">{state.data.notifications.map((n) =>
          <NotificationCard key={n.id} item={n} onRead={read} />)}</ul>}
    </section>
    {state.status === 'ready' && <section className="c-panel">
      <div className="c-head"><h2>Agent 執行紀錄</h2><span className="c-tag">工具呼叫</span></div>
      <p className="c-muted">每次重規劃呼叫的工具；金額都由各模組的計算函式產生，Agent 不能送出任何交易。</p>
      <RunList runs={state.data.runs} />
    </section>}
  </div>
}
