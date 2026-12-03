import { useEffect, useRef } from 'react'

type Target = { name: string; currency: string; net_amount: string; due_date: string }

/**
 * Confirmation before deleting an open obligation. Uses the native <dialog> in modal mode, so the
 * browser handles the backdrop, focus trapping and closing with Esc.
 */
export function DeleteObligationDialog({ target, amount, busy, error, onCancel, onConfirm }: {
  target: Target | null
  amount: string
  busy: boolean
  error: string
  onCancel: () => void
  onConfirm: () => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const cancelButton = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    const element = dialog.current
    if (!element) return
    if (target && !element.open) {
      element.showModal()
      cancelButton.current?.focus()  // the safe choice gets focus, not the destructive one
    }
    if (!target && element.open) element.close()
  }, [target])

  return (
    <dialog ref={dialog} className="a-dialog" aria-labelledby="a-delete-title"
      onCancel={(event) => {
        event.preventDefault()  // Esc: let the page state decide, and ignore it while deleting
        if (!busy) onCancel()
      }}
      onClick={(event) => {
        if (event.target === event.currentTarget && !busy) onCancel()  // click on the backdrop
      }}>
      {target && <div className="a-dialog-body">
        <h3 id="a-delete-title">刪除「{target.name}」？</h3>
        <p className="a-dialog-summary">{target.currency} {amount} · 截止日 {target.due_date}</p>
        <div className="a-dialog-columns">
          <div className="a-dialog-list a-dialog-removed">
            <strong>會一起刪除</strong>
            <ul>
              <li>這筆款項</li>
              <li>掛在這筆款項上的抵扣</li>
              <li>已選的付款方案</li>
            </ul>
          </div>
          <div className="a-dialog-list a-dialog-kept">
            <strong>會保留</strong>
            <ul>
              <li>收入</li>
              <li>其他款項</li>
            </ul>
          </div>
        </div>
        <p className="a-muted">付款方案與換匯計畫會重新規劃。刪錯了可以重新上傳並確認同一份文件，款項會再建立。</p>
        {error && <p role="alert" className="a-error">{error}</p>}
        <div className="a-dialog-actions">
          <button ref={cancelButton} type="button" className="a-secondary" disabled={busy} onClick={onCancel}>
            取消
          </button>
          <button type="button" className="a-danger" disabled={busy} onClick={onConfirm}>
            {busy ? '刪除中…' : '確定刪除'}
          </button>
        </div>
      </div>}
    </dialog>
  )
}
