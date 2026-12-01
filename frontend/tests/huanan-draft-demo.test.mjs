import assert from 'node:assert/strict'
import { test } from 'node:test'
import { confirmDraftDemo } from '../src/features/huanan/draftDemoPolicy.ts'

test('normal draft requires both review steps before confirming', () => {
  assert.equal(confirmDraftDemo('standard', false, true), 'review_required')
  assert.equal(confirmDraftDemo('standard', true, false), 'review_required')
  assert.equal(confirmDraftDemo('standard', true, true), 'confirmed')
})

test('a stale draft cannot be confirmed after review', () => {
  assert.equal(confirmDraftDemo('stale', true, true), 'stale')
})
