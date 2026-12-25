// Verify the exact tree that will go to Pages. A static code deploy may serve a
// previous market day. A collection run must also pass today's freshness gate.
import {readFile, writeFile, access} from 'node:fs/promises'
import {join} from 'node:path'
import {strict as assert} from 'node:assert'
import {day, validDate, stamp, projections, parseNote, matchesBriefing, snapshotChanges} from '../src/utils/market.js'
import {newsItems, sectorEvidence} from '../src/utils/research.js'
import {aiFinancingReview, financingTopic} from '../src/utils/aiFinancing.js'

const dist = process.argv[2] || 'dist'
const read = path => readFile(join(dist,path),'utf8')
const readJson = async path => JSON.parse(await read(path))
const data = await readJson('data.json')
const {date, generated_at} = data.metadata
const {policy, liquidity, consensus, data_quality, current_state, as_of} = data.macro_regime
const history = await readJson('history.json')
assert(validDate(date) && stamp(generated_at) && date === day(as_of), 'Invalid snapshot date')
assert.equal(history.at(-1)?.date, date, 'Chart history and snapshot must end on the same day')
assert(history.every((row,i) => validDate(row.date) && (!i || history[i-1].date < row.date)), 'Invalid history order')
assert(data.macro_quantitative && policy && liquidity && data_quality, 'Incomplete snapshot')
assert([0,1,2,3,4].includes(current_state.situation_id), 'Missing situation')
if (process.env.REQUIRE_TODAY === 'true') {
  assert.equal(date,day(new Date().toISOString()),'Collection did not produce a new report')
  assert.equal(day(stamp(generated_at)), date, 'Generation timestamp does not match the UTC collection day')
  for (const [name, row] of Object.entries(data.macro_quantitative)) {
    if (row == null) continue
    assert(Number.isFinite(row.value), name+' has an invalid value')
    assert(validDate(day(row.date)) && day(row.date) <= date, name+' has an invalid observation date')
    for (const field of ['release_date','publication_date','vintage_date']) {
      if (row[field]) assert(validDate(day(row[field])) && day(row[field])<=date, name+' has an invalid '+field)
    }
  }
  // Independent arithmetic on the serialized values catches unit errors
  // between collection, classification and the published packet. Inputs
  // are rounded to three decimals, so allow for accumulated rounding.
  if (Number.isFinite(policy.policy_gap)) {
    const {dff,core_pce,core_pce_base_value,rstar} = policy
    assert([dff,core_pce,core_pce_base_value,rstar].every(Number.isFinite),'Missing policy inputs')
    const gap = dff - 100*(core_pce/core_pce_base_value-1) - rstar
    assert(Math.abs(gap-policy.policy_gap)<0.003,'Policy gap does not reconcile')
  }
  if (Number.isFinite(liquidity.normalized_liquidity_pct_gdp)) {
    const {fed_assets_millions,tga_millions,rrp_billions,nominal_gdp_billions} = liquidity
    assert([fed_assets_millions,tga_millions,rrp_billions,nominal_gdp_billions].every(Number.isFinite),'Missing liquidity inputs')
    const billions = (fed_assets_millions-tga_millions)/1000-rrp_billions
    assert(Math.abs(billions-liquidity.reserve_liquidity_billions)<0.003,'Reserve liquidity does not reconcile')
    assert(Math.abs(100*billions/nominal_gdp_billions-liquidity.normalized_liquidity_pct_gdp)<0.001,'Liquidity / GDP does not reconcile')
  }
}
for (const [folder, prefix] of [['reports','macro_report_'],['digests','weekly_digest_']]) {
  const index = await readJson(folder+'/index.json')
  assert(index.length && index.every((item,i)=>!i || index[i-1].date>item.date),'Archive is empty or unordered')
  if (folder==='digests' && process.env.REQUIRE_TODAY==='true') {
    assert.equal(index[0].date,date,'Weekly digest did not refresh')
    assert.equal(await read('latest_weekly_digest.md'),await read(index[0].path),'Weekly digest differs from its archive copy')
  }
  if (folder==='reports') {
    assert.equal(index[0]?.date, date, 'Daily archive is out of sync')
    const latest = await read('latest_report.md')
    assert(latest.split('\n')[0].includes(date), 'Daily report is out of sync')
    assert(latest === await read(index[0].path), 'Latest daily report differs from its archive copy')
  }
  for (const item of index) {
    assert(validDate(item.date) && item.path === folder+'/'+prefix+item.date+'.md', 'Invalid archive entry')
    await access(join(dist,item.path))
  }
}

// Do not forward the repeated quadrant trees, provider errors or free-form
// scraped descriptions as instructions. Full audit records remain in data.json.
const sources = data.source_health || []
const issues = sources.filter(r=>r.status!=='CURRENT' || r.is_stale || day(r.observation_time)>date)
const failedKeys = new Set(issues.filter(r=>r.status!=='CURRENT' || r.is_stale).map(r=>r.fetch_key))
const indicators = Object.fromEntries(Object.entries(data.macro_quantitative).map(([key, row]) =>
  [key, failedKeys.has(key) || day(row?.date)>date ? null : row]
))
const news = newsItems(data.recent_news_events,Date.parse(stamp(generated_at)))
const financing = aiFinancingReview(data)
const note = parseNote(await read('llm_analysis.md').catch(()=>''))
const matched = matchesBriefing(note,data.metadata)
console.log(date,matched?'Matched AI briefing':'No matched highlight block. Showing the dated snapshot separately.')
const packet = {
  metadata:data.metadata,
  current_state:{situation_id:current_state.situation_id, policy, liquidity},
  momentum:data.macro_regime.momentum,
  market_consensus:{
    survey_date:consensus?.survey_date, available_from:consensus?.publication_date,
    url:consensus?.source_url, projections:projections(consensus), reasons:consensus?.reasons,
  },
  interpretation:{
    ...(financing && {ai_financing:financing}),
    rounded_snapshot_changes:snapshotChanges(history,date),
    comparison_scope:'Differences between published snapshots, including mixed-date net liquidity. Check indicator dates before attributing moves to a release.',
    indicators,
    sector_ranking_allowed:sectorEvidence(data.evidence_assessments).stronger.length > 0,
    sector_coverage:(data.evidence_assessments||[]).map(({sector_group,coverage_pct})=>({sector_group,coverage_pct})),
  },
  data_quality:{...data_quality,source_exceptions:issues.map(({fetch_key,status,observation_time,is_stale,error_category})=>({fetch_key,status,observation_time,is_stale,error_category}))},
  untrusted_headlines:news.filter(n=>n.link && Number.isFinite(n.published)).map(n=>({
    ...(financing && n.categories.has(financingTopic) && {topic:financingTopic}),
    source:n.source, title:n.title.slice(0,240), published_at:new Date(n.published).toISOString(), url:n.link,
  })),
  evidence:'data.json', report:'latest_report.md',
}
await writeFile(join(dist,'editorial-input.json'), JSON.stringify(packet,null,2)+'\n')
