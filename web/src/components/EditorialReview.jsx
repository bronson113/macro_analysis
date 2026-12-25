import {ArrowRight, Sparkles, Landmark, Waves, Activity} from 'lucide-react'
import {dateLabel, fmt, words, matchesBriefing} from '../utils/market'

const symbols = [Landmark, Waves, Activity]

function snapshotHighlights(data) {
  const {policy:p = {}, liquidity:l = {}, data_quality:q = {}} = data.macro_regime
  const m = data.macro_quantitative
  return [
    {title: 'Policy is '+ words(p.state).toLowerCase(), body: 'The real policy gap is '+fmt(p.policy_gap,3,' pp',true)+'. The neutral band runs from −0.50 to +0.50 pp.'},
    {title: 'Liquidity is '+words(l.state).toLowerCase(), body: 'Weekly reserve liquidity stands at '+fmt(l.normalized_liquidity_pct_gdp,2,'%')+' of GDP. Its historical percentile is '+fmt(l.current_percentile,1)+'.'},
    {title: 'Credit and volatility', body: 'High-yield spreads are '+fmt(m.high_yield_oas?.value,2,'%')+' and the VIX is '+fmt(m.vix?.value)+'. Overall data quality is '+words(q.quality).toLowerCase()+'.'},
  ]
}

export default function EditorialReview({data, note, pending, failed}) {
  const current = matchesBriefing(note,data.metadata) && !failed
  const items = current ? note.highlights : snapshotHighlights(data)
  return <section className="panel briefing">
    <svg className="wave" viewBox="0 0 225 90" aria-hidden="true">
      {Array.from({length:19},(_,i)=><path key={i} d={'M0 '+(70+i)+' C64 '+(70-i*4)+' 100 '+(44+i*4)+' 145 '+(26+i*2)+' S205 '+(i*3-31)+' 250 '+(i*2+4)}/>)}
    </svg>
    <h2><Sparkles size={21} className="blue" fill="var(--tint)"/>Daily briefing</h2>
    <div className="brief-meta">{current ? 'AI analysis' : 'Automated snapshot'} <span>·</span> {dateLabel(data.metadata.date)}</div>
    <div className="brief-items">
      {items.map(({title,body},i)=>{
        const Icon = symbols[i]
        return <div key={i} className="brief-item"><Icon size={18}/><div><h3>{title}</h3><p>{body}</p></div></div>
      })}
    </div>
    <div className="brief-footer">
      {current ? <a className="link" href="#reports/analysis">Read full analysis <ArrowRight/></a> :
        <><span className="muted">{failed ? 'AI note unavailable' : pending ? 'Checking AI note…' : 'AI update pending'}</span>
          {note && <a className="link" href="#reports/analysis">{dateLabel(note.date,{day:'numeric',month:'short'})} analysis <ArrowRight/></a>}</>}
    </div>
  </section>
}
