import { useState, type FormEvent } from 'react'
import './draft-demo.css'
import { confirmDraftDemo, demoDraft, type DraftDemoScenario } from './draftDemoPolicy'

type Outcome = ReturnType<typeof confirmDraftDemo>

export function DraftDemo() {
  const [scenario, setScenario] = useState<DraftDemoScenario>('standard')
  const [preview, setPreview] = useState<DraftDemoScenario>()
  const [reviewed, setReviewed] = useState(false)
  const [extra, setExtra] = useState(false)
  const [outcome, setOutcome] = useState<Outcome>()

  function reset() {
    setPreview(undefined)
    setReviewed(false)
    setExtra(false)
    setOutcome(undefined)
  }

  function confirm(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (preview && !outcome) setOutcome(confirmDraftDemo(preview, reviewed, extra))
  }

  return <section className="panel huanan-draft" aria-labelledby="huanan-draft-title">
    <div className="huanan-draft-heading">
      <h2 id="huanan-draft-title">匯款草稿示範</h2>
      <span>離線演練</span>
    </div>
    <p className="huanan-draft-note">本演練固定使用 USD 1,000 的示範學費。切換報價款項時，這筆草稿仍使用同一份示範資料。</p>
    {!preview ? <div className="huanan-draft-setup">
      <label htmlFor="huanan-draft-scenario">示範情境</label>
      <select id="huanan-draft-scenario" value={scenario} onChange={(event) => setScenario(event.target.value === 'stale' ? 'stale' : 'standard')}>
        <option value="standard">正常確認</option>
        <option value="stale">付款版本已更新</option>
      </select>
      <button type="button" onClick={() => setPreview(scenario)}>預覽草稿</button>
    </div> : <>
      <dl className="huanan-draft-details">
        <div className="huanan-draft-amount"><dt>匯款金額</dt><dd>{demoDraft.amount}</dd></div>
        <div><dt>收款人</dt><dd>{demoDraft.recipient}</dd></div>
        <div><dt>銀行代碼</dt><dd>{demoDraft.bankCode}</dd></div>
        <div><dt>付款參考編號</dt><dd>{demoDraft.reference}</dd></div>
        <div><dt>資料來源</dt><dd>{demoDraft.source}</dd></div>
      </dl>
      {outcome === 'confirmed' && <p className="huanan-draft-result" role="status">示範確認已完成 · 已模擬匯出 · 待確認收款</p>}
      {outcome === 'stale' && <p className="huanan-draft-result is-stale" role="alert">付款資料已更新，請重新建立草稿。</p>}
      {!outcome ? <form onSubmit={confirm}>
        <fieldset className="huanan-draft-review">
          <legend>確認前核對</legend>
          <label><input type="checkbox" checked={reviewed} onChange={(event) => setReviewed(event.target.checked)} /> 已核對收款資訊和金額</label>
          <label><input type="checkbox" checked={extra} onChange={(event) => setExtra(event.target.checked)} /> 同意首次匯款的額外確認</label>
        </fieldset>
        <div className="huanan-draft-actions">
          <button type="submit" disabled={!reviewed || !extra}>確認示範草稿</button>
          <button type="button" className="huanan-draft-secondary" onClick={reset}>取消預覽</button>
        </div>
      </form> : <button type="button" className="huanan-draft-secondary" onClick={reset}>重新開始示範</button>}
    </>}
  </section>
}
