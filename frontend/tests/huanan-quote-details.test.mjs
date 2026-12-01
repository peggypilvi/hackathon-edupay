import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'

const vite = await createServer({ configFile: false, server: { middlewareMode: true, ws: false }, optimizeDeps: { noDiscovery: true }, appType: 'custom' })
after(() => vite.close())
const { QuoteDetails } = await vite.ssrLoadModule('/src/features/huanan/QuoteDetails.tsx')

test('shows cash needs separately from breakdown and preserves zero amounts', () => {
  const html = renderToStaticMarkup(createElement(QuoteDetails, { quote: {
    eligible: true, cost_twd: '32650', new_cash_twd: '650',
    fee_breakdown: { existing_fx_used: '1000', wire_fee_twd: '0', cable_fee_twd: '150' },
    arrival_business_days: 5, latest_send_date: '2027-01-15',
  } }))
  assert.match(html, /TWD 650/)
  assert.match(html, /USD 1,000/)
  assert.match(html, /<dt>預估總成本<\/dt><dd>TWD 32,650<\/dd>/)
  assert.match(html, /<dt>郵電費<\/dt><dd>TWD 150<\/dd>/)
  assert.match(html, /TWD 0</)
  assert.match(html, /2027-01-15/)
  assert.doesNotMatch(html, /中轉行費/)
})

test('an unavailable quote has no fee details', () => {
  const html = renderToStaticMarkup(createElement(QuoteDetails, { quote: {
    eligible: false, cost_twd: null, new_cash_twd: null,
  } }))
  assert.equal(html, '')
})
