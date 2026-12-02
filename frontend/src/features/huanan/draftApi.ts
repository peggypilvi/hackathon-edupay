import { api, ApiError, type OptionsData } from '../funding/api'

export type DraftView = {
  id: string
  obligation_id: string
  option_id: string
  plan_revision: number
  currency: string
  amount: string
  new_cash_twd: string
  valid_until: string
  recipient_name: string
  recipient_bank_code: string
  payment_reference: string
  is_mock: true
}

export type DraftPreview = {
  draft: DraftView
  requires_extra_confirmation: boolean
}

export async function createSelectedDraft(obligationId: string): Promise<DraftPreview> {
  const { data, revision } = await api<OptionsData>(
    '/obligations/' + encodeURIComponent(obligationId) + '/options',
  )
  const selection = data.selection
  if (!selection?.offer_applied || selection.stale || selection.plan_revision !== revision ||
      selection.funding_revision !== data.funding_revision) {
    throw new ApiError('請先到付款方案選定或更新華南方案。', 409)
  }
  const response = await api<DraftPreview>('/huanan/drafts', {
    method: 'POST',
    body: JSON.stringify({
      obligation_id: obligationId,
      option_id: selection.option_id,
      expected_revision: revision,
    }),
  })
  return response.data
}

export class DraftConfirmationError extends ApiError {
  constructor(message: string, status: number, readonly code: string) { super(message, status) }
}

export async function confirmDraft(preview: DraftPreview) {
  const { draft } = preview
  const response = await fetch('/api/v1/huanan/drafts/' + encodeURIComponent(draft.id) + '/confirm', {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      reviewed: true,
      extra_confirmed: preview.requires_extra_confirmation,
      expected_revision: draft.plan_revision,
      idempotency_key: draft.id,
    }),
  })
  const payload = await response.json().catch(() => null)
  if (!response.ok) {
    throw new DraftConfirmationError(
      payload?.error?.message ?? '未收到確認結果，請重試同一筆草稿。',
      response.status, payload?.error?.code ?? '',
    )
  }
  if (payload?.data?.status !== 'confirmed_mock' || payload.data.is_mock !== true) {
    throw new ApiError('沒有收到有效的模擬確認結果，請重試同一筆草稿。', 502)
  }
  return payload.data as { status: 'confirmed_mock'; is_mock: true }
}
