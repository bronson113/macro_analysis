import {test} from 'node:test'
import assert from 'node:assert/strict'
import {aiFinancingReview,financingTopic,financingUpdate,watchStart,watchEnd} from './aiFinancing.js'
import {parseNote} from './market.js'

const now = new Date('2026-12-25T10:00:00Z')
test('only a matched briefing can contribute a short plain-text financing update',()=>{
  const {metadata} = sample()
  const note = parseNote('# Review 2026-12-24\n<!-- snapshot: '+metadata.generated_at+' -->\n## Interpretation\n**AI financing** Check supplier orders.\n\n## Highlights\n- **One** First.\n- **Two** Second.\n- **Three** Third.')
  assert.equal(financingUpdate(note,metadata),'Check supplier orders.')
  assert.equal(financingUpdate({...note,snapshot:'old'},metadata),null)
  assert.equal(financingUpdate({...note,markdown:note.markdown.replace('Interpretation','Data Quality')},metadata),null)
  assert.equal(financingUpdate({...note,markdown:note.markdown.replace('Check','<img>')},metadata),null)
  assert.equal(financingUpdate(null,metadata),null)
})

function sample(date='2026-12-24') {
  const macro_quantitative = {
    high_yield_oas:{value:3.55,date:'2026-12-23'},
    treasury_10y:{value:5.02,date:'2026-12-22'},
    breakeven_5y:{value:2.18,date:'2026-12-23'},
  }
  return {
    metadata:{date,generated_at:date+'T16:00:00Z'},macro_quantitative,
    source_health:Object.entries(macro_quantitative).map(([fetch_key,item])=>({
      fetch_key,observation_time:item.date,fetch_time:date+'T15:58:00Z',status:'CURRENT',is_stale:false,
    })),
  }
}

test('temporary review respects both UTC dates, even on an old deployment',()=>{
  assert.equal(watchStart,'2026-12-24')
  assert.equal(watchEnd,'2027-01-08')
  assert.equal(financingTopic,'AI infrastructure financing')
  assert.equal(aiFinancingReview(sample('2026-12-23'),now),null)
  assert.equal(aiFinancingReview(sample('2026-12-25'),now),null) // Later today
  assert.ok(aiFinancingReview(sample(watchStart),now))
  assert.ok(aiFinancingReview(sample(watchEnd),new Date('2027-01-08T23:59:59Z')))
  assert.equal(aiFinancingReview(sample(),new Date('2027-01-09T00:00:00Z')),null)
  assert.equal(aiFinancingReview(sample('2027-01-09'),new Date('2027-01-10T10:00:00Z')),null)
  assert.equal(aiFinancingReview({},now),null)
})

test('the dated comparison preserves original units, supports reversals and never alters scoring',()=>{
  const input = sample()
  input.macro_regime = {current_state:{situation_id:0}}
  const before = structuredClone(input)
  const r = aiFinancingReview(input,now)
  assert.deepEqual(input,before)
  assert.equal(r.baseline,'2026-12-18')
  assert.deepEqual(r.indicators.map(row=>[row.value_bp,row.change_bp,row.date]),[
    [355,-10,'2026-12-23'],[502,4,'2026-12-22'],[218,5,'2026-12-23'],
  ])
  assert.match(r.interpretation,/Narrower/)
  input.macro_quantitative.high_yield_oas.value=3.65
  assert.match(aiFinancingReview(input,now).interpretation,/unchanged/)
  input.macro_quantitative.high_yield_oas.value=3.89
  assert.match(aiFinancingReview(input,now).interpretation,/Wider/)
})

test('exclude each compromised signal independently without a claim about credit',()=>{
  for (const change of [
    x=>{x.source_health[0].status='ERROR'}, x=>{x.source_health[0].is_stale=true},
    x=>{x.source_health.shift()}, x=>{x.source_health[0].observation_time='2026-12-22'},
    x=>{x.macro_quantitative.high_yield_oas=null},
    x=>{x.macro_quantitative.high_yield_oas.unit='dollars'},
    x=>{x.macro_quantitative.high_yield_oas.value=NaN},
    x=>{x.macro_quantitative.high_yield_oas.date='2026-12-26'},
    x=>{x.macro_quantitative.high_yield_oas.vintage_date='2026-12-25'},
    x=>{x.macro_quantitative.high_yield_oas.publication_date='2026-12-25'},
  ]) {
    const input=sample()
    change(input)
    const r=aiFinancingReview(input,now)
    assert.ok(r.indicators[0].unavailable)
    assert.equal(r.indicators[0].change_bp,undefined)
    assert.equal(r.indicators[1].change_bp,4)
    assert.match(r.interpretation,/unavailable/)
  }
  const stale=aiFinancingReview(sample(),new Date('2026-12-28T10:00:00Z'))
  assert.ok(stale.indicators.every(row=>row.unavailable==='Stale snapshot'))
  const dated=aiFinancingReview(sample(watchEnd),new Date('2027-01-08T21:00:00Z'))
  assert.ok(dated.indicators.every(row=>row.unavailable==='Stale reading'))
})
