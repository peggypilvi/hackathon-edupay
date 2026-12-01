import { useState, type FormEvent } from 'react'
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

  return <section className="panel">
    <h2>匯款草稿示範</h2>
    <p>離線演練。使用固定的合成款項，確認結果只保留在這個畫面。</p>
    {!preview ? <>
      <p><label>示範情境{' '}
        <select value={scenario} onChange={(event) => setScenario(event.target.value === 'stale' ? 'stale' : 'standard')}>
          <option value="standard">正常確認</option>
          <option value="stale">草稿建立後，付款版本更新</option>
        </select>
      </label></p>
      <button type="button" onClick={() => setPreview(scenario)}>預覽示範草稿</button>
    </> : <>
      <dl className="records">
        <div><dt>收款人</dt><dd>{demoDraft.recipient}</dd></div>
        <div><dt>銀行代碼</dt><dd>{demoDraft.bankCode}</dd></div>
        <div><dt>付款參考編號</dt><dd>{demoDraft.reference}</dd></div>
        <div><dt>匯款金額</dt><dd>{demoDraft.amount}</dd></div>
        <div><dt>資料來源</dt><dd>{demoDraft.source}</dd></div>
      </dl>
      {outcome === 'confirmed' && <p role="status">示範確認已完成。</p>}
      {outcome === 'stale' && <p role="alert">付款資料已更新。請重新建立草稿後再確認。</p>}
      {!outcome && <form onSubmit={confirm}>
        <p><label><input type="checkbox" checked={reviewed} onChange={(event) => setReviewed(event.target.checked)} /> 我已核對收款資訊和匯款金額</label></p>
        <p><label><input type="checkbox" checked={extra} onChange={(event) => setExtra(event.target.checked)} /> 我同意進行首次匯款的額外確認</label></p>
        <button type="submit" disabled={!reviewed || !extra}>確認示範草稿</button>
      </form>}
      <p><button type="button" onClick={reset}>{outcome ? '重新開始示範' : '取消預覽'}</button></p>
    </>}
  </section>
}
