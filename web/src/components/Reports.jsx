import {useState} from 'react'
import {CalendarDays, ChevronLeft, ChevronRight, Download, Printer} from 'lucide-react'
import {useResource} from '../hooks/useResource'
import {dateLabel, validDate} from '../utils/market'
import {compactDigest} from '../utils/markdownSource'
import MarkdownContent from './MarkdownComponents'
import {Retry} from './Common'

const modes = {daily: 'Daily reports', weekly:'Weekly digests', analysis:'AI analysis'}

export default function Reports({snapshot, mode, requested, note, noteResource, version}) {
  const current = Object.hasOwn(modes, mode) ? mode : 'daily'
  const ai = current === 'analysis'
  const daily = current === 'daily'
  const folder = daily ? 'reports' : 'digests'
  const index = useResource(ai ? null : folder + '/index.json', version)
  const dates = index.value?.filter(r=>validDate(r?.date)) ?? []
  const position = requested ? dates.findIndex(r=>r.date === requested) : 0
  const selected = dates[position]
  const path = selected ? folder+'/'+(daily?'macro_report_':'weekly_digest_') + selected.date + '.md' :
    daily?'latest_report.md':'latest_weekly_digest.md'
  const doc = useResource(ai || (!selected && (requested || index.loading)) ? null : path, version)
  const [section,setSection] = useState('')
  const body = ai ? note?.markdown : current==='weekly' && doc.value ? compactDigest(doc.value) : doc.value
  const resource = ai ? noteResource : doc
  const sections = body?.split(/(?=^## )/gm) ?? []
  const date = ai ? note?.date : selected?.date
  const setDate = d => {window.location.hash = 'reports/'+current+'/'+d}
  return <section className="panel reports">
    <div className="report-controls">
      <nav aria-label="Report types">{Object.entries(modes).map(([key,label])=><a key={key} href={'#reports/'+key} aria-current={key===current?'page':undefined}>{label}</a>)}</nav>
      {!ai && !!dates.length && <div className="date-controls">
        <button className="icon-button" disabled={!dates[position+1]} aria-label="Older report" onClick={()=>setDate(dates[position+1].date)}><ChevronLeft size={18}/></button>
        <label><CalendarDays size={16}/>
          <select value={date ?? ''} aria-label="Report date" onChange={e=>setDate(e.target.value)}>
            {!date && <option value="" disabled>Choose a date</option>}
            {dates.map(r=><option key={r.date} value={r.date}>{dateLabel(r.date)}</option>)}
          </select>
        </label>
        <button className="icon-button" disabled={position < 1} aria-label="Newer report" onClick={()=>setDate(dates[position-1].date)}><ChevronRight size={18}/></button>
      </div>}
    </div>
    {index.error && !ai && <Retry label="the report archive" resource={index}/>}
    {!ai && requested && position===-1 && !index.loading ? <p className="placeholder">This date is unavailable. <a className="link" href={'#reports/'+current}>Open latest</a></p> :
      resource.error || !body ? ai && !resource.loading && !resource.error ? <p className="placeholder">No dated analysis is available.</p> : <Retry label="report" resource={resource}/> :
        <div className="reader">
          <aside>
            <div className="reader-nav">
              <h2>In this report</h2>
              {sections.map((s,i)=><button aria-pressed={section===String(i)} key={i} onClick={()=>{
                setSection(String(i))
                document.getElementById('part-'+i)?.scrollIntoView({block:'start'})
              }}>{i===0?'Overview':s.split('\n')[0].replace(/^## (?:\d+\. )?/,'').replaceAll('*','')}</button>)}
              <div><a className="button" href={import.meta.env.BASE_URL+(ai?'llm_analysis.md':path)} download><Download size={15}/>Download</a>
                <button className="icon-button" onClick={()=>window.print()} aria-label="Print report"><Printer size={18}/></button></div>
            </div>
          </aside>
          <article className="prose">
            {ai && snapshot && date!==snapshot.date && <p className="warning">This analysis covers {dateLabel(date)}. The latest snapshot is {dateLabel(snapshot.date)}.</p>}
            {ai && snapshot && date===snapshot.date && note.snapshot!==snapshot.generated_at && <p className="warning">This note could not be matched to the latest collection on this date. Check the daily report for current readings.</p>}
            {daily && /Fed balance-sheet consensus.*horizon: .[012] months?\b/i.test(body) && <p className="warning">This archived report includes a short-term Fed assets projection. It falls outside the 3–9 month consensus window and should be excluded from that comparison.</p>}
            {sections.map((s,i)=><section id={'part-'+i} key={i}><MarkdownContent content={s}/></section>)}
          </article>
        </div>}
  </section>
}
