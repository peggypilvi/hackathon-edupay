import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, money } from '../funding/api'
import { confirmDraft, createSelectedDraft, type DraftPreview } from './draftApi'
import './draft-demo.css'

export function DraftFlow({ obligationId, linked }: { obligationId: string; linked: boolean }) {
  const [preview, setPreview] = useState<DraftPreview>()
  const [reviewed, setReviewed] = useState(false)
  const [extra, setExtra] = useState(false)
  const [status, setStatus] = useState<'ready' | 'busy' | 'confirmed' | 'stale'>('ready')
  const [error, setError] = useState('')
  const draft = preview?.draft
  const busy = status === 'busy'

  function reset() {
    setPreview(undefined)
    setReviewed(false)
    setExtra(false)
    setError('')
    setStatus('ready')
  }

  async function create() {
    setError('')
    setStatus('busy')
    try {
      setPreview(await createSelectedDraft(obligationId))
    } catch (error) {
      setError(error instanceof ApiError ? error.message : '無法建立草稿，請重試。')
    } finally {
      setStatus('ready')
    }
  }

  async function confirm(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!preview || busy || !reviewed || (preview.requires_extra_confirmation && !extra)) return
    setError('')
    setStatus('busy')
    try {
      await confirmDraft(preview)
      setStatus('confirmed')
    } catch (error) {
      const stale = error instanceof ApiError && error.status === 409
      setError(error instanceof ApiError ? error.message : '未收到確認結果，請重試確認同一筆草稿。')
      setStatus(stale ? 'stale' : 'ready')
    }
  }

  return <section className="panel huanan-draft">
    <div className="huanan-draft-heading"><h2>匯款草稿</h2><span>模擬交易</span></div>
    {!linked ? <p>連結模擬華南帳戶後即可建立草稿。</p> :
      !obligationId ? <p>請先在繳費管理確認一筆可付款的款項。</p> :
      !draft ? <>
        <p>請先在<Link to="/comparison">付款方案</Link>選定華南方案。</p>
        <button type="button" disabled={busy} onClick={() => void create()}>{busy ? '建立中…' : '建立模擬草稿'}</button>
      </> : <>
        <dl className="huanan-draft-details">
          <div className="huanan-draft-amount"><dt>匯款金額</dt><dd>{money(draft.amount, draft.currency)}</dd></div>
          <div><dt>需新準備的資金</dt><dd>{money(draft.new_cash_twd, 'TWD')}</dd></div>
          <div><dt>收款人</dt><dd>{draft.recipient_name}</dd></div>
          <div><dt>銀行代碼</dt><dd>{draft.recipient_bank_code}</dd></div>
          <div><dt>付款參考編號</dt><dd>{draft.payment_reference}</dd></div>
        </dl>
        {status === 'confirmed' && <p className="huanan-draft-result" role="status">模擬交易已確認</p>}
        {status === 'stale' ? <button type="button" onClick={reset}>返回並重新取得草稿</button> :
          status !== 'confirmed' && <form onSubmit={(event) => void confirm(event)}>
            <fieldset className="huanan-draft-review" disabled={busy}>
              <legend>確認前核對</legend>
              <label><input type="checkbox" checked={reviewed} onChange={(event) => setReviewed(event.target.checked)} /> 已核對收款資訊和金額</label>
              {preview.requires_extra_confirmation && <label>
                <input type="checkbox" checked={extra} onChange={(event) => setExtra(event.target.checked)} /> 同意額外確認
              </label>}
            </fieldset>
            <div className="huanan-draft-actions">
              <button type="submit" disabled={busy || !reviewed || (preview.requires_extra_confirmation && !extra)}>
                {busy ? '確認中…' : '確認模擬交易'}
              </button>
              <button type="button" className="huanan-draft-secondary" disabled={busy} onClick={reset}>關閉預覽</button>
            </div>
          </form>}
      </>}
    {error && <p role="alert" className="huanan-draft-result is-stale">{error}</p>}
  </section>
}
