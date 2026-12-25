import test from 'node:test'
import assert from 'node:assert/strict'
import { companyRows, missingReasons, newsItems, sectorEvidence, sortCompanies } from './research.js'

test('headlines prioritize official and macro news, merge syndicated labels and exclude future stories', () => {
  const items = newsItems([
    { title: '[A - Alpha] Shared headline', category: 'Sector Bellwether: A (Cloud)', link: 'https://example.org/news', published_at: '2026-01-28T10:00:00Z' },
    { title: '[B - Bravo] Shared headline', category: 'Sector Bellwether: B (Cloud)' },
    { title: 'Macro &amp; policy - Daily', source: 'Daily', summary: 'Macro &amp; policy&nbsp;Daily', published_at: 'Wed, 28 Jan 2026 08:00:00 GMT' },
    { title: 'Fed release', link: 'https://www.federalreserve.gov/news', published_at: '2026-01-27T10:00:00Z' },
    { title: 'Too new', published_at: '2026-01-29T10:00:00Z' },
  ], Date.parse('2026-01-28T12:00:00Z'))
  assert.deepEqual(items.map(item => item.title), ['Fed release', 'Macro & policy', 'Shared headline'])
  assert.deepEqual([...items[2].categories], ['A', 'B'])
  assert.equal(items[1].summary, '')
  assert.equal(items[2].link, 'https://example.org/news')
})

test('stories with unsafe or malformed sources have no outbound link', () => {
  for (const link of ['javascript:alert(0)', '//example.org', 'http://example.org', 'https://localhost', 'https://example.org@other.org', '', null]) {
    assert.equal(newsItems([{ title: 'News', link }])[0].link, null)
  }
})

function sector(sector_group, score, posture = 'NEUTRAL') {
  return { sector_group, score, posture, score_range: [-10, 10], coverage_pct: 70 }
}

test('ranking requires a usable directional posture and four points between distinct sectors', () => {
  const neutral = [sector('A', 2), sector('B', -2)]
  assert.equal(sectorEvidence(neutral).stronger.length, 0)
  const duplicate = [sector('A', 2, 'WATCH'), sector('A', -2), sector('C', -1.99)]
  assert.equal(sectorEvidence(duplicate).weaker.length, 0)
  const invalid = [{ ...sector('Z', -4, 'AVOID'), score_range: [-1] }, { ...sector('Y', 8, 'WATCH'), coverage_pct: null }]
  assert.deepEqual(sectorEvidence([...neutral, ...invalid]).sectors, neutral)
  const result = sectorEvidence([sector('A', 2, 'WATCH'), sector('B', -2)])
  assert.equal(result.spread, 4)
  assert.equal(result.stronger.length, 1)
  assert.equal(result.weaker.length, 1)
})

test('ranking never splits tied scores between groups or exceeds three per side', () => {
  const highest = ['A', 'B', 'C', 'D'].map(s => sector(s, 5, 'WATCH'))
  const result = sectorEvidence([...highest, sector('E', -2), sector('F', -1)])
  assert.deepEqual(result.stronger, highest.slice(0, 3))
  assert.deepEqual(result.weaker.map(s => s.sector_group), ['E', 'F'])
  const gaps = missingReasons({ factors: [{ quality: 'current' }, { quality: 'missing', missing_reason: 'No history' }] })
  assert.deepEqual(gaps, ['No history'])
})

test('company research joins by symbol and preserves zeroes while sorting missing values last', () => {
  const stocks = companyRows({
    individual_stock_constituents: [{ ticker: 'A', price: null }, { ticker: 'B', price: 0 }, { ticker: 'C', price: 1 }],
    constituent_assessments: [{ ticker: 'C', posture: 'WATCH' }, { ticker: 'A', posture: 'NEUTRAL' }],
  })
  assert.deepEqual(stocks.map(s => s.posture), ['NEUTRAL', null, 'WATCH'])
  assert.deepEqual(sortCompanies(stocks, 'price', true).map(s => s.ticker), ['B', 'C', 'A'])
  assert.deepEqual(sortCompanies(stocks, 'price', false).map(s => s.ticker), ['C', 'B', 'A'])
  assert.deepEqual(stocks.map(s => s.ticker), ['A', 'B', 'C'])
})
