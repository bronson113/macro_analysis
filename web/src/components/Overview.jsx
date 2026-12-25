import {ArrowRight, ArrowUpRight, ChevronDown, Landmark, Waves, Info} from 'lucide-react'
import {dateLabel, fmt, projections, stamp, words} from '../utils/market'
import {newsItems} from '../utils/research'
import MarketChart, {Quotes} from './MarketChart'
import {Retry} from './Common'
import AiFinancingWatch from './AiFinancingWatch'

function NewsPreview({data}) {
  const news = newsItems(data.recent_news_events, Date.parse(stamp(data.metadata.generated_at))).slice(0,5)
  return <section className="panel headlines">
    <div className="panel-head"><h2>Latest news</h2><a className="link" href="#research">View all <ArrowRight/></a></div>
    {news.map(n=><a className="story" href={n.link||'#research'} target={n.link?'_blank':undefined} rel="noreferrer" key={n.title}>
      <span>{n.source || 'News'} · {Number.isFinite(n.published) ? dateLabel(new Date(n.published).toISOString()) : 'Undated'}</span>
      <h3>{n.title}<ArrowUpRight size={16}/></h3>
    </a>)}
    {!news.length && <p className="muted">No headlines for this snapshot.</p>}
  </section>
}

function Momentum({policy, liquidity}) {
  return <div className="momentum">
    <h3>Momentum</h3><span>30 days</span><span>90 days</span>
    {[[policy,'Policy gap'],[liquidity,'Liquidity / GDP']].map(([axis,name])=><div key={name} className="momentum-row">
      <span>{name}</span>
      {[30,90].map(n=>{
        const key = 'momentum_'+n+'d'
        return <div key={n}><b>{fmt(axis[key+'_value'],3,' pp',true)}</b><small>{words(axis[key])}</small>
          {axis[key+'_date'] && <small>vs {dateLabel(axis[key+'_date'],{month:'short',day:'numeric'})}</small>}</div>
      })}
    </div>)}
  </div>
}

function Regime({regime, guide}) {
  const {policy:p={}, liquidity:l={}, quadrant:q={}, consensus:c={}, data_quality:d={}} = regime
  const id = regime.current_state.situation_id ?? q.situation_id
  return <section className="panel regime">
    <div className="panel-head"><h2>Macro regime <button className="info" aria-label="How regimes work" onClick={guide}><Info size={16}/></button></h2>
      <button className="situation" onClick={guide}>Situation {id ?? 'unavailable'} <ChevronDown size={15}/></button>
    </div>
    <div className="levels">
      <div><span><Landmark size={17}/>Policy stance</span><strong>{words(p.state)}</strong>
        <span>Real policy gap <b>{fmt(p.policy_gap,3,' pp',true)}</b></span>
      </div>
      <div><span><Waves size={17}/>Reserve liquidity</span><strong>{words(l.state)}</strong>
        <span>{fmt(l.normalized_liquidity_pct_gdp,2,'% of GDP')} · Percentile {fmt(l.current_percentile,1)}</span>
      </div>
    </div>
    <Momentum policy={p} liquidity={l}/>
    <div className="consensus">
      <h3>Market consensus</h3>
      <span className="muted">NY Fed survey · {dateLabel(c.survey_date)}</span>
      {projections(c).map(s=><div key={s.label}><span>{s.label}</span><b>{words(s.direction)}{s.level && ' · '+s.level}</b>
        <small>{s.level ? s.target+' · '+s.horizon+' months' : s.direction==='STALE' ? 'Survey over 120 days old' : 'No supported 3–9 month reading'}</small>
      </div>)}
    </div>
    <details>
      <summary>Interpretation and data quality <ChevronDown size={17}/></summary>
      <p>{q.description || 'Interpretation unavailable.'}</p>
      <p>Data quality · {words(d.quality)}. {[...new Set([...(d.policy_reasons || []),...(d.liquidity_reasons || [])])].join('. ')}</p>
      <a className="link" href="#quality">Inspect inputs <ArrowRight/></a>
    </details>
  </section>
}

const comparison = ['sp500','net_liquidity']
export default function Overview({data, history, historyResource, brief, guide, note}) {
  return <>
    <Quotes history={history} data={data}/>
    {historyResource.error && <Retry label="chart history" resource={historyResource}/>}
    <div className="overview-grid">
      {historyResource.value ? <MarketChart history={history} metrics={comparison} title="S&P 500 vs. net liquidity"/> :
        <section className="panel chart-panel">{historyResource.error ? <p>Historical charts unavailable.</p> : <Retry label="chart" resource={historyResource}/>}</section>}
      {brief}
      <AiFinancingWatch data={data} note={note}/>
      <Regime regime={data.macro_regime} guide={guide}/>
      <NewsPreview data={data}/>
    </div>
  </>
}
