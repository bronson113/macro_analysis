export const rows = value => Array.isArray(value) ? value.filter(Boolean) : []

function safeArticleUrl(value) {
  if (typeof value !== 'string' || /[\s\\]/.test(value)) return null
  try {
    const url = new URL(value)
    if (url.protocol !== 'https:' || url.username || url.password || url.port) return null
    if (!/^(?:[a-z0-9-]+\.)+[a-z]{2,}$/.test(url.hostname) || /\.(local|localhost|lan|internal)$/.test(url.hostname)) return null
    return url.href
  } catch {
    // A missing or malformed link should not remove the story from the feed.
  }
  return null
}

function cleanText(value) {
  return typeof value === 'string'
    ? value.replaceAll('&amp;', '&').replaceAll('&nbsp;', ' ').replaceAll('&#39;', "'")
      .replaceAll('&quot;', '"').replace(/\s+/g, ' ').trim()
    : ''
}

function snippet(summary, title) {
  const text = cleanText(summary)
  if (title.startsWith(text) || text.startsWith(title)) return ''
  // Scraped summaries end abruptly at the upstream character limit.
  return text.length >= 195 && !/[.!?…]$/.test(text) ? text.replace(/\s+\S*$/, '') + '…' : text
}

// The previous feed repeated the same syndicated story for every ticker in it.
export function newsItems(events, asOf = Infinity) {
  const articles = new Map()
  for (const event of rows(events)) {
    const source = cleanText(event.source).replace(/\s+\([A-Z.-]+\)$/, '')
    let title = cleanText(event.title).replace(/^\[[\w.-]+ - [^\]]+\]\s*/, '')
    if (source && title.endsWith(' - ' + source)) title = title.slice(0, -source.length - 3)
    const published = Date.parse(event.published_at)
    if (!title || published > asOf) continue
    const key = title.toLowerCase()
    const category = cleanText(event.category)
    const ticker = category.match(/^Sector Bellwether: ([\w.-]+)/)?.[1]
    if (!articles.has(key)) {
      const link = safeArticleUrl(event.url || event.link)
      const official = link && ['www.federalreserve.gov', 'www.bea.gov', 'www.bls.gov'].includes(new URL(link).hostname)
      articles.set(key, {
        title, source, published, link, summary: snippet(event.summary, title),
        priority: official ? 0 : ticker ? 2 : 1, topics: new Set(), categories: new Set(),
      })
    }
    const item = articles.get(key)
    if (category) item.categories.add(ticker || category)
    for (const tag of rows(event.topic_tags)) {
      if (typeof tag === 'string') item.topics.add(tag.replaceAll('_', ' '))
    }
  }
  const time = item => Number.isFinite(item.published) ? item.published : -Infinity
  return [...articles.values()].sort((a, b) => a.priority - b.priority || time(b) - time(a))
}

export function missingReasons(item) {
  const missing = rows(item.missing_evidence)
  const evidence = missing.length ? missing : rows(item.factors).filter(f => f.quality !== 'current')
  return evidence.map(f => typeof f === 'string' ? f : f.missing_reason || f.explanation)
    .filter(reason => typeof reason === 'string' && reason.trim())
}

// Mirror the report's eligibility and tie handling. Keep the full records for inspection.
export function sectorEvidence(assessments) {
  const byGroup = new Map()
  for (const row of rows(assessments)) {
    const { sector_group: name, score, score_range: range, coverage_pct: coverage, posture } = row
    if (typeof name !== 'string' || !name.trim() || byGroup.has(name)) continue
    if (!Number.isFinite(score) || !Number.isFinite(coverage) || coverage < 0 || coverage > 100) continue
    if (!Array.isArray(range) || range.length !== 2 || !range.every(Number.isFinite) || range[0] > range[1]) continue
    if (['NEUTRAL', 'WATCH', 'AVOID'].includes(posture)) byGroup.set(name, row)
  }
  const sectors = [...byGroup.values()]
  const scores = sectors.map(s => s.score)
  const spread = sectors.length > 1 ? Math.max(...scores) - Math.min(...scores) : null
  let stronger = []
  let weaker = []
  if (spread >= 4 && sectors.some(s => s.posture !== 'NEUTRAL')) {
    const high = [...sectors].sort((a, b) => b.score - a.score)
    const low = [...sectors].sort((a, b) => a.score - b.score)
    // Keep tied scores on the same side even when that means fewer than six rows.
    for (let count = 1; count <= Math.min(3, high.length - 1); count++) {
      const bottom = low.filter(s => s.score < high[count - 1].score).slice(0, 3)
      if (bottom.length && count + bottom.length >= stronger.length + weaker.length) {
        stronger = high.slice(0, count)
        weaker = bottom
      }
    }
  }
  return { sectors, spread, stronger, weaker }
}

export function companyRows(data) {
  const assessments = new Map(rows(data.constituent_assessments).map(a => [a.ticker, a]))
  return rows(data.individual_stock_constituents).filter(s => typeof s.ticker === 'string' && s.ticker)
    .map(stock => {
      const assessment = assessments.get(stock.ticker)
      const posture = assessment?.posture || stock.relative_posture
      return {
        ...stock, assessment, name: cleanText(stock.name),
        peer: cleanText(stock.peer_cohort || stock.group) || null,
        relative_valuation_status: cleanText(stock.relative_valuation_status || assessment?.relative_valuation_status),
        posture: ['NEUTRAL', 'WATCH', 'AVOID'].includes(posture) ? posture : null,
      }
    })
}

export function sortCompanies(stocks, field, ascending) {
  return [...stocks].sort((a, b) => {
    const x = a[field]
    const y = b[field]
    if (x == null || y == null) return Number(x == null) - Number(y == null)
    const diff = typeof x === 'string' ? x.localeCompare(y) : x - y
    return ascending ? diff : -diff
  })
}
