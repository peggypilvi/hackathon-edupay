import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { createServer } from 'vite'

const vite = await createServer({
  configFile: false, server: { middlewareMode: true, ws: false },
  optimizeDeps: { noDiscovery: true }, appType: 'custom',
})
after(() => vite.close())
const { createSelectedDraft, confirmDraft } = await vite.ssrLoadModule('/src/features/huanan/draftApi.ts')

const preview = { draft: { id: 'mock-draft', plan_revision: 8 }, requires_extra_confirmation: true }
const data = {
  funding_revision: 5,
  selection: { offer_applied: true, option_id: 'huanan-wire', plan_revision: 8, funding_revision: 5 },
}
const response = (payload, status = 200) => Response.json(payload, { status })

test('draft uses the current selected option, revision and cookie session', async (t) => {
  const fetch = t.mock.method(globalThis, 'fetch', async (path, init) => {
    assert.equal(init.credentials, 'same-origin')
    if (path === '/api/v1/obligations/tuition/options') return response({ data, revision: 8 })
    assert.equal(path, '/api/v1/huanan/drafts')
    assert.equal(init.method, 'POST')
    assert.deepEqual(JSON.parse(init.body), {
      obligation_id: 'tuition', option_id: 'huanan-wire', expected_revision: 8,
    })
    return response({ data: preview, revision: 8 })
  })
  assert.deepEqual(await createSelectedDraft('tuition'), preview)
  assert.equal(fetch.mock.callCount(), 2)
})

test('stale funding prevents posting a draft', async (t) => {
  const fetch = t.mock.method(globalThis, 'fetch', async () =>
    response({ data: { ...data, funding_revision: 6 }, revision: 8 }))
  await assert.rejects(createSelectedDraft('tuition'), { status: 409 })
  assert.equal(fetch.mock.callCount(), 1)
})

test('confirmation retries keep exactly the same request and reject an invalid response', async (t) => {
  let attempt = 0
  const fetch = t.mock.method(globalThis, 'fetch', async (path, init) => {
    assert.equal(path, '/api/v1/huanan/drafts/mock-draft/confirm')
    assert.deepEqual(JSON.parse(init.body), {
      reviewed: true, extra_confirmed: true, expected_revision: 8, idempotency_key: 'mock-draft',
    })
    if (++attempt === 1) throw new TypeError('network interrupted')
    if (attempt === 2) return response({ data: {}, revision: 8 })
    return response({ data: { status: 'confirmed_mock', is_mock: true }, revision: 8 })
  })
  await assert.rejects(confirmDraft(preview), /network interrupted/)
  await assert.rejects(confirmDraft(preview), { status: 502 })
  assert.deepEqual(await confirmDraft(preview), { status: 'confirmed_mock', is_mock: true })
  assert.equal(fetch.mock.callCount(), 3)
})

test('confirmation preserves the rejection reason so duplicate and stale can be handled separately', async (t) => {
  t.mock.method(globalThis, 'fetch', async () => response({
    error: { code: 'OBLIGATION_ALREADY_CONFIRMED', message: '這筆款項已有模擬確認紀錄。' },
  }, 409))
  await assert.rejects(confirmDraft(preview), { status: 409, code: 'OBLIGATION_ALREADY_CONFIRMED' })
})
