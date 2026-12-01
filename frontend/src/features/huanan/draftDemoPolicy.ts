export type DraftDemoScenario = 'standard' | 'stale'

export const demoDraft = {
  recipient: '示範大學（虛構）',
  bankCode: 'DEMO',
  reference: 'DEMO-01',
  amount: 'USD 1,000',
  source: '示範學費單（合成資料）',
  requiresExtraConfirmation: true,
} as const

export function confirmDraftDemo(scenario: DraftDemoScenario, reviewed: boolean, extra: boolean) {
  if (!reviewed || (demoDraft.requiresExtraConfirmation && !extra)) return 'review_required'
  if (scenario === 'stale') return 'stale'
  return 'confirmed'
}
