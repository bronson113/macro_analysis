import {useEffect, useId, useMemo, useRef, useState} from 'react'
import {ArrowDownRight, ArrowUpRight, Info, Maximize2, Download} from 'lucide-react'
import {series, ranges, rangeRows, dateLabel, change, fmt, reading} from '../utils/market'
import {Dialog} from './Common'

function scaleFor(rows, key) {
  const values = rows.map(row => row[key]).filter(Number.isFinite)
  if (!values.length) return null
  const min = Math.min(...values), max = Math.max(...values)
  const step = (max-min || Math.max(Math.abs(max),1) * .1) / 5
  const power = 10 ** Math.floor(Math.log10(step))
  const interval = Math.ceil(step / power) * power
  const center = Math.round((min+max) / (interval*2)) * interval
  const low = center - interval * 3
  return {low, interval, y: v => 1 - (v-low)/(interval*6)}
}

// A path ends at each missing value. No zeroes or synthetic values in the plot.
function paths(rows, key, scale, width, height, x) {
  const segments = []
  rows.forEach((r,i) => {
    if (!Number.isFinite(r[key])) return
    const p = [x(i)*width, scale.y(r[key])*height].map(v=>v.toFixed(2))
    if (!i || !Number.isFinite(rows[i-1][key])) segments.push([])
    segments.at(-1).push(p)
  })
  return segments.map(a => ({line:'M'+a.join(' L'), area:'M'+a.join(' L')+' V'+height+' H'+a[0][0]+' Z'}))
}

function Spark({rows, metric}) {
  const id = useId()
  const values = rows.map(r=>r[metric]).filter(Number.isFinite)
  if (values.length < 2) return null
  const min = Math.min(...values), max = Math.max(...values)
  const scale = {y: v => max === min ? .5 : .07 + .78 * (max-v)/(max-min)}
  const lines = paths(rows,metric,scale,120,52,i=>i/(rows.length-1))
  return <svg className="spark" viewBox="0 0 120 52" preserveAspectRatio="none" aria-hidden="true">
    <defs><linearGradient id={id} x2="0" y2="1"><stop stopColor="currentColor" stopOpacity=".21"/><stop offset="1" stopColor="currentColor" stopOpacity="0"/></linearGradient></defs>
    {lines.map(({line,area},i) => <g key={i}><path d={area} fill={'url(#'+id+')'}/><path d={line} fill="none" stroke="currentColor" vectorEffect="non-scaling-stroke" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round"/></g>)}
  </svg>
}

export function Quotes({history, data}) {
  const rows = rangeRows(history, '3M')
  return <section className="quotes" aria-label="Three-month market changes">
    {['sp500','treasury_10y','dxy','vix'].map(key => {
      const item = data.macro_quantitative[key]
      const source = data.source_health?.find(r=>r.fetch_key===key)
      const stale = source && (source.status !== 'CURRENT' || source.is_stale)
      const delta = !stale && Number.isFinite(item?.value) && rows.at(-1)?.date === data.metadata.date ? change(rows, key) : null
      const direction = delta?.value > 0 ? 'positive' : delta?.value < 0 ? 'negative' : 'muted'
      const Arrow = delta?.value > 0 ? ArrowUpRight : ArrowDownRight
      return <a className={'panel quote ' + direction} href={'#markets/'+key} key={key}
        title={series[key][0] + ' · Observed ' + dateLabel(item?.date) + ' · Explore series'}>
        <span className="quote-title">{series[key][0]}{key === 'treasury_10y' ? ' yield' : ''}</span>
        <strong>{reading(key, item?.value)}</strong>
        <span className="quote-change">{delta ? <><b>{!!delta.value && <Arrow size={16} strokeWidth={2.6}/>}{delta.label}</b><span className="muted">3M</span></> : stale ? 'Stale · '+dateLabel(item?.date) : 'Change unavailable'}</span>
        {delta && <Spark rows={rows} metric={key}/>}
      </a>
    })}
  </section>
}

const colors = ['var(--chart)', 'var(--amber)']
function Plot({rows, metrics}) {
  const [index, setIndex] = useState(null)
  const [width,setWidth] = useState(620)
  const box = useRef()
  const id = useId()
  useEffect(()=>{
    const observer = new ResizeObserver(([entry])=>setWidth(entry.contentRect.width))
    observer.observe(box.current)
    return ()=>observer.disconnect()
  },[])
  const {x, lines} = useMemo(() => {
    const times = rows.map(r=>Date.parse(r.date))
    const x = i => (times[i]-times[0]) / (times.at(-1)-times[0] || 1)
    const lines = metrics.map((key,i)=>{
      const scale = scaleFor(rows,key)
      if (!scale) return null
      return {key, scale, color: colors[i], pieces: paths(rows,key,scale,1000,300,x)}
    })
    return {x, lines}
  },[rows,metrics])
  const active = rows[index] ? index : rows.length-1
  const count = Math.min(Math.max(2, Math.floor(width/88)), 8, rows.length-1)
  const days = (Date.parse(rows.at(-1)?.date) - Date.parse(rows[0]?.date))/86400000
  function move(e) {
    const rect = box.current.getBoundingClientRect()
    const f = (e.clientX-rect.left)/rect.width
    let i = rows.findIndex((_,j)=>x(j)>=f)
    if (i < 0) i = rows.length-1
    if (i && f-x(i-1) < x(i)-f) i--
    setIndex(i)
  }
  function navigate(e) {
    const next = {ArrowLeft: active-1, ArrowRight: active+1, Home:0, End:rows.length-1, Escape:null}
    if (Object.hasOwn(next,e.key)) {
      e.preventDefault()
      setIndex(e.key==='Escape' ? null : Math.max(0,Math.min(rows.length-1,next[e.key])))
    }
  }
  const available = rows.length >= 2 && lines.some(l=>l?.pieces.some(p=>p.line.includes(' L')))
  const selected = rows[active]
  return <div className={'plot '+(metrics.length===1?'single':'')} ref={box}
    role="slider" aria-label="Inspect chart by date" aria-valuemin={0} aria-valuemax={Math.max(0,rows.length-1)} aria-valuenow={Math.max(0,active)}
    aria-valuetext={selected ? dateLabel(selected.date)+' '+metrics.map(k=>series[k][0]+' '+reading(k,selected[k])).join(', ') : 'No readings'}
    tabIndex={0} onPointerMove={move} onPointerDown={move} onPointerLeave={()=>setIndex(null)} onKeyDown={navigate} onBlur={()=>setIndex(null)}>
    {!available ? <div className="placeholder">Insufficient history for this period.</div> : <>
      {[0,1,2,3,4,5,6].map(i=><div key={i} className="grid-line" style={{bottom:i/6*100+'%'}}>
        {lines.map((line,j)=>{
          if (!line) return null
          const {low,interval} = line.scale
          const v = low + i*interval
          const unit = series[line.key][1]
          return <span key={j} className={j?'right':'left'}>{fmt(v,interval >= 1 ? (Number.isInteger(interval)?0:1) : 2,unit === '%' ? '%' : '')}</span>
        })}
      </div>)}
      {Array.from({length:count+1},(_,i)=>{
        const time = new Date(Date.parse(rows[0].date)+days*86400000*i/count)
        return <span key={i} className="date-tick" style={{left:i/count*100+'%'}}>{dateLabel(time.toISOString(),days>240?{month:'short',year:'2-digit'}:{month:'short',day:'numeric'})}</span>
      })}
      <svg viewBox="0 0 1000 300" preserveAspectRatio="none" aria-hidden="true" className="chart-svg">
        <defs><linearGradient id={id} x2="0" y2="1"><stop stopColor="var(--chart)" stopOpacity=".14"/><stop offset="1" stopColor="var(--chart)" stopOpacity=".005"/></linearGradient></defs>
        {lines.map((line,i)=>line?.pieces.map(({line:d,area},j)=><g key={i+'-'+j}>
          {!i && <path d={area} fill={'url(#'+id+')'}/>}
          <path d={d} fill="none" stroke={line.color} strokeWidth="2.2" vectorEffect="non-scaling-stroke" strokeLinejoin="round" strokeLinecap="round"/>
        </g>))}
      </svg>
      {index !== null && <div className="crosshair" style={{left:x(active)*100+'%'}}/>}
      {lines.map(l=>l && Number.isFinite(selected[l.key]) && <i className="point" key={l.key} style={{background:l.color, left:x(active)*100+'%',top:l.scale.y(selected[l.key])*100+'%'}}/>)}
      {index !== null && <div className="chart-tooltip" style={{left:x(active)*100+'%', transform:x(active)>.5?'translateX(calc(-100% - 10px))':'translateX(10px)'}}>
        <strong>{dateLabel(selected.date)}</strong>
        {lines.map(l=>l && <div key={l.key}><i style={{background:l.color}}/>{series[l.key][0]} <b>{reading(l.key, selected[l.key])}</b></div>)}
      </div>}
    </>}
  </div>
}

export default function MarketChart({history, metrics, title, expanded=false, initialRange='1Y'}) {
  const [range, setRange] = useState(initialRange)
  const [show, setShow] = useState(false)
  const [info, setInfo] = useState(false)
  const [hidden, setHidden] = useState(null)
  const rows = useMemo(()=>rangeRows(history,range),[history,range])
  const visible = useMemo(()=>metrics.filter(key=>key!==hidden),[metrics,hidden])
  return <section className={'chart-panel '+(expanded?'':'panel')} aria-label={title}>
    <div className="panel-head">
      {!expanded && <h2>{title} <button className="info" aria-label="About this chart" aria-expanded={info} onClick={()=>setInfo(!info)}><Info size={16}/></button></h2>}
      <div className="chart-tools">
        <div className="ranges" aria-label="Time period">
          {Object.keys(ranges).filter(v=>expanded||!['3Y','10Y'].includes(v)).map(r=><button key={r} aria-pressed={r===range} onClick={()=>setRange(r)}>{r}</button>)}
        </div>
        {expanded ? <a className="icon-button" href={import.meta.env.BASE_URL+'history.json'} download title="Download all history" aria-label="Download all history"><Download size={17}/></a> :
          <button className="icon-button" aria-label="Expand chart" onClick={()=>setShow(true)}><Maximize2 size={17}/></button>}
      </div>
    </div>
    {info && <div className="chart-info">{metrics.map(k=><p key={k}><b>{series[k][0]}</b> · {series[k][2]}</p>)}<p>Each line uses its own scale. Use the arrow keys to inspect each date.</p></div>}
    <div className="legend">{metrics.map((key,i)=><button key={key} aria-pressed={hidden!==key} disabled={metrics.length===1}
      onClick={()=>setHidden(hidden===key?null:key)}><i style={{background:hidden===key?'var(--muted)':colors[visible.indexOf(key)]}}/>{series[key][0]}{series[key][1] && ' ('+series[key][1].trim()+')'}{metrics.length>1 && <span className="sr-only"> {i?'right':'left'} axis</span>}</button>)}
      {ranges[range]>36 && <span>Weekly averages</span>}
    </div>
    <Plot key={range+visible.join()} rows={rows} metrics={visible}/>
    {show && <Dialog wide title={title} onClose={()=>setShow(false)}><MarketChart expanded history={history} metrics={metrics} title={title} initialRange={range}/></Dialog>}
  </section>
}
