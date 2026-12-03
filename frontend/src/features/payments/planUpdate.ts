/** Result of the automatic re-plan A asks C for after a confirm or an edit (see DECISIONS). */
export type PlanUpdate =
  | { status: 'updated'; event_id: string; run_id: string | null; changed_fields: unknown[] }
  | { status: 'skipped'; reason: string; event_id?: string }
  | { status: 'failed'; event_id: string; error_code: string }

/** One sentence for the page; `null` when nothing was re-planned and nothing needs saying. */
export function planUpdateMessage(update: PlanUpdate | undefined): string | null {
  if (!update) return null
  if (update.status === 'updated') return '付款方案與換匯計畫已依新資料重新規劃，變動內容請到「AI 通知」查看。'
  if (update.status === 'failed') return '資料已儲存，但自動重新規劃沒有完成。請到「AI 通知」頁重新規劃。'
  return null
}
