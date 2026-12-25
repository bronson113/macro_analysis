import { prepareChartData } from './chartAggregation.js'

export const series = {
  sp500: ['S&P 500', '', 'The broad US equity benchmark, in index points.'],
  net_liquidity: ['Net liquidity', '$B', 'Fed assets less the Treasury account and overnight reverse repos. The daily dollar proxy can mix observation dates. The regime uses a separate weekly, GDP-normalized reading.'],
  treasury_10y: ['10Y Treasury', '%', 'The yield on a US Treasury security with ten years to maturity.'],
  treasury_2y: ['2Y Treasury', '%', 'The two-year Treasury yield is sensitive to expected short-term rates.'],
  spread_10y_2y: ['10Y − 2Y spread', ' pp', 'A negative spread indicates an inverted yield curve.'],
  vix: ['VIX', '', 'Implied 30-day volatility derived from S&P 500 options.'],
  dxy: ['US Dollar Index', '', 'The US dollar against a basket of foreign currencies.'],
  high_yield_oas: ['High-yield spread', '%', 'Extra yield on US high-yield debt over Treasuries, adjusted for embedded options.'],
  policy_rate: ['Fed funds rate', '%', 'The effective federal funds rate. The policy regime also accounts for core inflation and the neutral rate.'],
  cpi_yoy: ['CPI inflation', '%', 'Year-over-year change in consumer prices. The policy gap uses core PCE inflation.'],
  fed_assets: ['Fed assets', '$B', 'Assets on the Federal Reserve balance sheet.'],
  tga: ['Treasury account', '$B', 'The Treasury General Account holds the federal government’s cash at the Fed.'],
  rrp: ['Overnight RRP', '$B', 'Cash placed overnight at the Fed through reverse repurchase agreements.'],
  real_yield_10y: ['Real yield proxy', '%', 'A historical estimate of the 10-year yield less inflation. Older snapshots use different inflation measures.'],
}

export const ranges = { '1M': 1, '3M': 3, '6M': 6, '1Y': 12, '3Y': 36, '5Y': 60, '10Y': 120 }
export const day = v => String(v ?? '').slice(0, 10)
export const validDate = v => /^\d{4}-\d\d-\d\d$/.test(v) && Number.isFinite(Date.parse(v)) && day(new Date(v).toISOString()) === v
export function dateLabel(v, options = { month: 'short', day: 'numeric', year: 'numeric' }) {
  return validDate(day(v)) ? new Date(day(v)).toLocaleDateString('en-US', { timeZone: 'UTC', ...options }) : 'Unavailable'
}

export function stamp(v) {
  if (!v) return null
  const iso = /(?:Z|[+-]\d\d:?\d\d)$/i.test(v) ? v : v + 'Z'
  return Number.isFinite(Date.parse(iso)) ? new Date(iso).toISOString() : null
}

export const fmt = (n, precision = 2, suffix = '', signed = false) => Number.isFinite(n)
  ? n.toLocaleString('en-US', {minimumFractionDigits: precision, maximumFractionDigits: precision, signDisplay: signed ? 'exceptZero' : 'auto'}).replace('-', '−') + suffix
  : '—'

export function reading(key, n) {
  const unit = series[key]?.[1]
  return unit === '$B' && Number.isFinite(n) ? '$' + fmt(n, 2, 'B') : fmt(n, 2, unit)
}

export const words = s => typeof s === 'string' && s ? s[0].toUpperCase() + s.slice(1).toLowerCase().replaceAll('_',' ') : 'Unavailable'

export function historyRows(input, asOf) {
  const rows = new Map()
  for (const row of input) {
    if (!validDate(row?.date) || row.date > asOf) continue
    // Backfilled rows hold both weekly levels in millions, daily runs in billions.
    // Confirm the accounting identity before converting the paired legacy columns.
    const {fed_assets: assets, tga, rrp, net_liquidity: net} = row
    if (assets > 100000) {
      const millions = [tga, rrp, net].every(Number.isFinite) && Math.abs((assets - tga) / 1000 - rrp - net) < 0.1
      rows.set(row.date, {...row, fed_assets: millions ? assets / 1000 : null, tga: millions ? tga / 1000 : null})
    } else rows.set(row.date, row)
  }
  return [...rows.values()].sort((a,b) => a.date.localeCompare(b.date))
}

export function rangeRows(history, range) {
  if (!history.length) return []
  const end = new Date(history.at(-1).date)
  const cutoff = new Date(Date.UTC(end.getUTCFullYear(), end.getUTCMonth() - ranges[range] + 1, 0))
  cutoff.setUTCDate(Math.min(cutoff.getUTCDate(), end.getUTCDate()))
  const start = day(cutoff.toISOString())
  return prepareChartData(history.filter(r => r.date >= start))
}

export function change(rows, key) {
  const last = rows.at(-1)?.[key], base = rows[0]?.[key]
  if (rows.length < 2 || !Number.isFinite(last) || !Number.isFinite(base)) return null
  const rate = ['%', ' pp'].includes(series[key][1])
  if (!rate && !base) return null
  const delta = rate ? 100 * (last - base) : 100 * (last - base) / Math.abs(base)
  const digits = rate ? 0 : 2
  return { value: Number(delta.toFixed(digits)), label: fmt(delta, digits, rate ? ' bp' : '%', true) }
}

// These are rounded dashboard snapshots, not two consecutive trading sessions.
// State units explicitly so a change in yields is never read as a percentage.
export function snapshotChanges(history, asOf) {
  const [prior,current] = historyRows(history,asOf).slice(-2)
  if (!prior || !current || current.date !== asOf) return null
  const metrics = {}
  for (const [key,[,unit]] of Object.entries(series)) {
    const previous = prior[key], latest = current[key]
    if (![previous,latest].every(Number.isFinite)) continue
    const rate = unit === '%' || unit === ' pp'
    metrics[key] = {
      previous, latest, unit:unit.trim() || 'index points',
      change:Number(((latest-previous)*(rate ? 100 : 1)).toFixed(2)),
      change_unit:rate ? 'bp' : unit || 'index points',
    }
  }
  return {from:prior.date, to:current.date, metrics}
}

export function matchesBriefing(note, metadata) {
  return Boolean(metadata?.generated_at && note?.date === metadata.date &&
    note.snapshot === metadata.generated_at && note.highlights.length === 3 &&
    note.highlights.every(item=>item.body.trim()))
}

export function projections(survey = {}) {
  return ['policy','balance_sheet'].map((axis,i) => {
    const metric = survey.metrics?.find(m => m.metric === (i ? 'FED_BALANCE_SHEET_ASSETS' : 'FED_FUNDS_RATE'))
    // A top-level target can refer to the other metric. Only use it for a
    // legacy single-metric record that explicitly identifies its series.
    const legacy = survey.metric === (i ? 'FED_BALANCE_SHEET_ASSETS' : 'FED_FUNDS_RATE') && !survey.metrics
    const horizon = metric?.horizon_months ?? (legacy ? survey.horizon_months : null)
    const quality = survey[axis + '_quality'] ?? survey.quality
    const value = i ? survey.expected_fed_assets : survey.expected_policy_rate ?? survey.expected_dff
    const eligible = horizon >= 3 && horizon <= 9 && Number.isFinite(value) && ['OK','PARTIAL'].includes(quality)
    return {
      label: i ? 'Fed balance sheet' : survey.policy_basis === 'DFF' ? 'Effective fed funds' : 'Fed funds target / midpoint',
      direction: eligible ? survey[axis + '_direction'] ?? 'UNAVAILABLE' : quality === 'STALE' ? 'STALE' : 'UNAVAILABLE',
      level: !eligible ? null : i ? '$' + fmt(value, 0, 'B') : fmt(value, 2, '%'),
      target: eligible ? metric?.period ?? dateLabel(metric?.target_date ?? (legacy ? survey.target_date : null)) : null,
      horizon: eligible ? horizon : null,
    }
  })
}

export function parseNote(markdown) {
  const date = markdown?.split('\n')[0].match(/\d{4}-\d{2}-\d{2}/)?.[0]
  if (!validDate(date)) return null
  const section = markdown.split(/^## Highlights\s*$/im)[1]?.split(/^## /m)[0] ?? ''
  const highlights = Array.from(section.matchAll(/^-[ \t]+\*\*([^*\n]{1,90})\*\*[ \t]*([^\n]*)/gm), ([, title, body]) => {
    const clean = body.replace(/\[([^\]]+)\]\([^)]+\)/g,'$1').replace(/[*`]/g,'')
    return { title: title.replace(/[.:]$/, ''), body: clean.length > 150 ? clean.split(/(?<=[.!?])\s/)[0].slice(0,140).replace(/\s+\S*$/, '…') : clean }
  })
  const snapshot = markdown.match(/<!-- snapshot: ([^ ]+) -->/)?.[1]
  return {date, highlights, markdown, snapshot}
}
