import {test} from 'node:test'
import assert from 'node:assert/strict'
import {change, historyRows, matchesBriefing, parseNote, projections, rangeRows, reading, snapshotChanges, stamp} from './market.js'

test('only a complete note on the matching snapshot can supply current highlights',()=>{
  const metadata = {date:'2026-12-24',generated_at:'2026-12-24T17:26:00.1245Z'}
  const note = parseNote('# Review 2026-12-24\n<!-- snapshot: '+metadata.generated_at+' -->\n## Highlights\n- **One** First.\n- **Two** Second.\n- **Three** Third.')
  assert.ok(matchesBriefing(note,metadata))
  assert.equal(matchesBriefing({...note,snapshot:null},metadata),false)
  assert.equal(matchesBriefing(note,{...metadata,generated_at:'2026-12-24T17:26:00.1246Z'}),false)
  assert.equal(matchesBriefing({...note,highlights:note.highlights.slice(1)},metadata),false)
  assert.equal(matchesBriefing(null,metadata),false)
})

test('editorial comparisons stop at the published date and express yields in bp',()=>{
  const rows = [{date:'2026-12-18',high_yield_oas:3.58, tga:925,sp500:7000},
    {date:'2026-12-21',high_yield_oas:3.55,tga:923.5,sp500:null},
    {date:'2026-12-22',high_yield_oas:2.00}]
  const delta = snapshotChanges(rows,'2026-12-21')
  assert.equal(delta.from,'2026-12-18')
  assert.equal(delta.metrics.high_yield_oas.change,-3)
  assert.equal(delta.metrics.high_yield_oas.change_unit,'bp')
  assert.equal(delta.metrics.tga.change,-1.5)
  assert.equal(delta.metrics.tga.change_unit,'$B')
  assert.equal(delta.metrics.sp500,undefined)
  assert.equal(snapshotChanges(rows,'2026-12-19'),null)
})

test('normalizes the known legacy paired units only with a matching proxy and rejects future rows', () => {
  const rows = historyRows([
    {date:'2026-09-30', fed_assets:6700000, tga:850000, rrp:5, net_liquidity:5845},
    {date:'2026-10-01', fed_assets:6700, tga:850, rrp:5, net_liquidity:5845},
    {date:'2026-10-02', fed_assets:6700000, tga:850, rrp:5, net_liquidity:5845},
    {date:'2026-10-03', fed_assets:7000},
    {date:'2026-09-31', fed_assets:7000},
  ],'2026-10-02')
  assert.deepEqual(rows.map(r=>r.fed_assets),[6700,6700,null])
  assert.deepEqual(rows.map(r=>r.tga),[850,850,null])
})

test('calendar windows work across missing sessions and month ends', () => {
  const rows = [{date:'2024-02-28'}, {date:'2024-02-29',treasury_10y:4.21,sp500:5000},{date:'2024-03-31',treasury_10y:4.31,sp500:5025}]
  const month = rangeRows(rows, '1M')
  assert.equal(month.length,2)
  assert.equal(change(month,'treasury_10y').label,'+10 bp')
  assert.equal(change(month,'sp500').label,'+0.50%')
  assert.equal(change(rows,'vix'),null)
  assert.equal(reading('treasury_10y',0),'0.00%')
  assert.equal(reading('vix',null),'—')
})

test('never display a one-month Fed assets projection as six-month consensus',()=>{
  const survey = {quality:'OK', expected_dff:4.38, expected_fed_assets:6802, policy_direction:'TIGHTENING',balance_sheet_direction:'EXPANDING',
    metrics:[{metric:'FED_FUNDS_RATE',horizon_months:6},{metric:'FED_BALANCE_SHEET_ASSETS',horizon_months:1}]}
  const [policy,assets] = projections(survey)
  assert.equal(policy.level,'4.38%')
  assert.equal(assets.level,null)
  assert.equal(assets.horizon,null)
  assert.equal(assets.target,null)
  assert.equal(assets.direction,'UNAVAILABLE')
  const absent = projections({...survey,metrics:[survey.metrics[0]],horizon_months:6})[1]
  assert.equal(absent.level,null)
  assert.equal(absent.horizon,null)
  assert.equal(projections({...survey,quality:'STALE'})[0].direction,'STALE')
})

test('dated highlight blocks take precedence over older editorial headings and carry their snapshot',()=>{
  const md = '# Review — 2026-12-24\n## Editorial interpretation\n- **Old** Other\n<!-- snapshot: 2026-12-24T17:26:00Z -->\n## Highlights\n- **New** A direct observation.\n## Other\n- **Other** Unrelated'
  const note = parseNote(md)
  assert.deepEqual(note.highlights,[{title:'New',body:'A direct observation.'}])
  assert.equal(note.snapshot,'2026-12-24T17:26:00Z')
  assert.equal(parseNote('# Undated'),null)
  assert.equal(stamp('2026-12-24T17:26:01.138235'),'2026-12-24T17:26:01.138Z')
})
