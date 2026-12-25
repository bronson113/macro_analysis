import {day, matchesBriefing, stamp, validDate} from './market.js'
import {buildFreshnessStatus} from './dashboardPresentation.js'

// The same dated evidence goes to the overview and editorial handoff. Neither
// the current quadrant nor sector scores are inputs to this comparison.
export const watchStart = '2026-12-24'
export const watchEnd = '2027-01-08'
export const financingTopic = 'AI infrastructure financing'
const baseline = '2026-12-18' // Last session before the December 19 discussion.
const comparisons = [
  ['high_yield_oas', 'US high-yield spread', 'BAMLH0A0HYM2', 365],
  ['treasury_10y', '10Y Treasury', 'DGS10', 498],
  ['breakeven_5y', '5Y inflation breakeven', 'T5YIE', 213],
]

const evidence = [
  {
    date:'2026-12-17', label:'Micron',
    text:'The midpoint of its revenue guidance implies 6.9% quarterly growth after 17.3%. Financing was one of several risks to near-term NAND sales. Micron raised its 2027–28 data center DRAM demand forecast.',
    url:'https://s25.q4cdn.com/621799436/files/doc_financials/2027/q1/Q1FY27-Prepared-Remarks.pdf#page=5',
    figures:'https://www.sec.gov/Archives/edgar/data/723125/000072312526000042/a2027q1ex991-pressrelease.htm',
  },
  {
    date:'2026-12-14', label:'Oracle',
    text:'Oracle said it had funded its investment plans through fiscal 2030. That statement excludes refinancing existing debt.',
    url:'https://www.sec.gov/Archives/edgar/data/1341439/000119312526495937/orcl-ex99_1.htm',
  },
  {
    date:'2026-12-16', label:'Raylan Finance',
    text:'TeraWulf’s subsidiary priced $5.25B of secured notes at a 10.25% coupon. Anthropic agreed to share the interest expense. Closing remained conditional at pricing.',
    url:'https://www.sec.gov/Archives/edgar/data/1083301/000162828026079803/tectonic-exx991pressreleas.htm',
  },
  {
    date:'2026-12-15', label:'New York Fed',
    text:'John Williams linked persistent price pressure to AI demand outpacing supply. His view alone cannot establish the committee’s next rate decision.',
    url:'https://www.newyorkfed.org/newsevents/speeches/2026/wil261215',
  },
]

const checks = [
  {date:'2026-12-28', label:'Planned Raylan closing', text:'Check whether the issuer confirmed funding on the announced terms.', url:'https://investors.terawulf.com/news-events/press-releases'},
  {date:'2026-12-30', label:'FOMC minutes', text:'Check how widely officials shared concerns about AI spending and inflation.', url:'https://www.federalreserve.gov/newsevents/2026-december.htm'},
  {date:watchEnd, label:'Post-holiday review', text:'Look for wider spreads alongside project delays or supplier order cuts. Completed financings and steady orders would weaken that view.'},
]

// Optional plain-text follow-up. Keep citations in the complete dated note.
export function financingUpdate(note, metadata) {
  if (!matchesBriefing(note, metadata)) return null
  const section = note.markdown?.split(/^## Interpretation\s*$/m)[1]?.split(/^## /m)[0]
  return section?.match(/^(?:- )?\*\*AI financing\*\*[ \t]+([^\n<>*[\]]{1,240})$/m)?.[1]?.trim() || null
}

function compare(data, [key, label, series, base_bp], stale) {
  const item = data.macro_quantitative?.[key]
  const date = day(item?.date)
  const cutoff = data.metadata.date
  const health = data.source_health?.find(h=>h.fetch_key === key)
  const source = {key, label, base_bp, url:'https://fred.stlouisfed.org/series/'+series}
  const unavailable = reason => ({...source, unavailable:reason})
  if (stale) return unavailable('Stale snapshot')
  if (!health || health.status !== 'CURRENT' || health.is_stale) return unavailable('Check source')
  if (!Number.isFinite(item?.value) || (item.unit && item.unit !== 'percent')) return unavailable('Missing reading')
  if (!validDate(date) || date <= baseline || date > cutoff || day(health.observation_time) !== date ||
      [item.vintage_date, item.publication_date, item.release_date, health.fetch_time]
        .some(t=>t && (!validDate(day(t)) || day(t) > cutoff))) return unavailable('Check dates')
  if (Date.parse(cutoff) - Date.parse(date) > 7 * 86400000) return unavailable('Stale reading')
  const value_bp = Math.round(item.value * 100)
  return {...source, date, value_bp, change_bp:value_bp - base_bp}
}

export function aiFinancingReview(data, now = new Date()) {
  const today = day(now.toISOString())
  const cutoff = data?.metadata?.date
  const generatedAt = stamp(data?.metadata?.generated_at)
  if (!validDate(cutoff) || cutoff < watchStart || cutoff > today || today > watchEnd ||
      !generatedAt || day(generatedAt) !== cutoff || Date.parse(generatedAt) > now.getTime()) return null
  const stale = buildFreshnessStatus({generatedAt, now}).tone === 'stale'
  const indicators = comparisons.map(row => compare(data, row, stale))
  const spread = indicators[0].change_bp
  const credit = spread == null ? 'The broad credit comparison is unavailable.'
    : spread < 0 ? 'Narrower spreads weaken the case for stress across credit markets.'
    : spread > 0 ? 'Wider spreads point to higher risk premiums across credit markets.'
    : 'The broad spread is unchanged from the baseline.'
  return {
    question:'Are financing costs delaying data center orders?',
    through:watchEnd, baseline, indicators, evidence, checks,
    interpretation:credit+' Check each project’s terms and delivery dates separately.',
  }
}
