import { useEffect, useRef } from 'react'

/** What one delete confirmation says. `null` closes the dialog. */
export type DeleteTarget = {
  title: string
  summary: string
  removed: string[]
  kept: string[]
  note: string
}

/**
 * Confirmation before deleting an obligation, a deduction or an income. Uses the native <dialog> in
 * modal mode, so the browser handles the backdrop, focus trapping and closing with Esc.
 */
export function DeleteObligationDialog({ target, busy, error, onCancel, onConfirm }: {
  target: DeleteTarget | null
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
        <h3 id="a-delete-title">{target.title}</h3>
        <p className="a-dialog-summary">{target.summary}</p>
        <div className="a-dialog-columns">
          <div className="a-dialog-list a-dialog-removed">
            <strong>會一起刪除</strong>
            <ul>{target.removed.map((line) => <li key={line}>{line}</li>)}</ul>
          </div>
          <div className="a-dialog-list a-dialog-kept">
            <strong>會保留</strong>
            <ul>{target.kept.map((line) => <li key={line}>{line}</li>)}</ul>
          </div>
        </div>
        <p className="a-muted">{target.note}</p>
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
