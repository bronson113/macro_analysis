import {useEffect, useState} from 'react'
import {ChevronDown, Cpu} from 'lucide-react'
import {aiFinancingReview, financingTopic, financingUpdate, watchEnd} from '../utils/aiFinancing'
import {dateLabel, fmt, stamp} from '../utils/market'
import {newsItems} from '../utils/research'
import './aiFinancing.css'

const shortDate = date => dateLabel(date, {month:'short',day:'numeric'})
const expires = Date.parse(watchEnd) + 86400000

function Reading({row}) {
  const spread = row.key === 'high_yield_oas'
  return <span className="ai-reading">
    <span>{row.label}</span>
    {row.unavailable ? <small>{row.unavailable}</small> :
      <span><b>{spread ? fmt(row.value_bp,0,' bp') : fmt(row.value_bp / 100,2,'%')}</b>
        <small>{fmt(row.change_bp,0,' bp',true)} · {shortDate(row.date)}</small>
      </span>}
  </span>
}

export default function AiFinancingWatch({data, note}) {
  const [expired,setExpired] = useState(false)
  const review = aiFinancingReview(data)
  const visible = !!review && !expired
  useEffect(()=>{
    if (!visible) return
    // Also retire the watch in an open tab with a cached snapshot.
    const timer = setTimeout(()=>setExpired(true),expires-Date.now())
    return ()=>clearTimeout(timer)
  },[visible])
  if (!visible) return null

  const update = financingUpdate(note,data.metadata)
  const news = newsItems(data.recent_news_events,Date.parse(stamp(data.metadata.generated_at)))
    .filter(item=>item.categories.has(financingTopic) && item.link && Number.isFinite(item.published)).slice(0,2)
  return <details className="panel ai-watch">
    <summary>
      <span className="ai-title"><strong><Cpu size={17}/>AI financing watch</strong>
        <span>{review.question}</span>
      </span>
      <span className="ai-readings">
        {review.indicators.map(row=><Reading key={row.key} row={row}/>)}
      </span>
      <span className="ai-toggle">Evidence <ChevronDown size={16}/></span>
      <span className="ai-dates">Since {shortDate(review.baseline)} · Through {dateLabel(review.through)} UTC</span>
    </summary>
    <div className="ai-evidence">
      <div>
        <h3>What companies and policymakers said</h3>
        {review.evidence.map(item=><p key={item.label}>
          <a href={item.url} target="_blank" rel="noreferrer">{item.label} · {shortDate(item.date)}</a>
          {' '}{item.text} {item.figures && <a href={item.figures} target="_blank" rel="noreferrer">Results</a>}
        </p>)}
      </div>
      <div>
        <h3>What would change the outlook?</h3>
        {update && <p><a href="#reports/analysis">AI analysis · {shortDate(note.date)}</a> {update}</p>}
        <p>{review.interpretation}</p>
        {review.checks.map(check=><p key={check.date}>
          <b>{shortDate(check.date)} · {check.url ?
            <a href={check.url} target="_blank" rel="noreferrer">{check.label}</a> : check.label}</b>
          {' '}{check.text}
        </p>)}
        {news.length>0 && <div className="ai-news"><h3>Related coverage</h3>
          {news.map(n=><p key={n.title}>{shortDate(new Date(n.published).toISOString())} · <a href={n.link} target="_blank" rel="noreferrer">{n.title}</a></p>)}
        </div>}
        <p className="ai-sources">Dec 18 baseline · {review.indicators.map(item=>
          <a key={item.key} href={item.url} target="_blank" rel="noreferrer">{item.label} {fmt(item.base_bp / 100,2,'%')}</a>)}</p>
      </div>
    </div>
  </details>
}
