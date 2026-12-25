import {Component, lazy, Suspense, useEffect, useMemo, useState} from 'react'
import {BookOpen, Moon, Sun, FileText, RefreshCw, ArrowRight, Menu, X} from 'lucide-react'
import {Guide, Retry} from './components/Common'
import Overview from './components/Overview'
import EditorialReview from './components/EditorialReview'
import {useResource} from './hooks/useResource'
import {dateLabel, historyRows, parseNote, stamp} from './utils/market'
import {buildFreshnessStatus} from './utils/dashboardPresentation'

const Markets = lazy(()=>import('./components/Markets'))
const Reports = lazy(()=>import('./components/Reports'))
const Research = lazy(()=>import('./components/Research'))
const DataQuality = lazy(()=>import('./components/DataQuality'))
const pages = {overview:'Overview', markets:'Markets', research:'Research', reports:'Reports', quality:'Data quality'}

class PageBoundary extends Component {
  state = { failed:false }
  static getDerivedStateFromError() { return {failed:true} }
  render() {
    return this.state.failed ? <section className="panel placeholder" role="alert">
      This view couldn’t open. <button className="button" onClick={()=>window.location.reload()}>Reload</button>
      <a className="link" href={import.meta.env.BASE_URL+'latest_report.md'}>Daily report</a>
    </section> : this.props.children
  }
}

function Header({page, guide}) {
  const [dark, setDark] = useState(()=>{
    try {return localStorage.getItem('theme')==='dark'} catch {return false}
  })
  const [open, setOpen] = useState(false)
  useEffect(()=>{
    const theme = dark?'dark':'light'
    document.documentElement.dataset.theme = theme
    try {localStorage.setItem('theme',theme)} catch { /* Private browsing */ }
  },[dark])
  return <header className="top-bar" onKeyDown={e=>{if(e.key==='Escape')setOpen(false)}}>
    <div className="wrap">
      <a href="#overview" className="brand" onClick={()=>setOpen(false)}><img src={import.meta.env.BASE_URL+'favicon.svg'} alt=""/>MacroSignal</a>
      <nav id="main-nav" aria-label="Main" className={open?'open':''}>
        {Object.entries(pages).map(([id,label])=><a key={id} href={'#'+id} onClick={()=>setOpen(false)} aria-current={id===page?'page':undefined}>{label}</a>)}
      </nav>
      <div className="utilities">
        <button onClick={guide} className="guide" aria-label="Macro guide"><BookOpen size={18}/><span>Macro guide</span></button>
        <button className="icon-button" onClick={()=>setDark(!dark)} aria-label={dark?'Switch to light mode':'Switch to dark mode'}>{dark?<Sun size={19}/>:<Moon size={19}/>}</button>
        <button aria-label="Menu" aria-expanded={open} aria-controls="main-nav" className="icon-button menu" onClick={()=>setOpen(!open)}>{open?<X/>:<Menu/>}</button>
      </div>
    </div>
  </header>
}

function App() {
  const [route,setRoute] = useState(location.hash.slice(1))
  const [guide,setGuide] = useState(false)
  const [version,setVersion] = useState(0)
  const [id,sub,requested] = route.split('/')
  const page = Object.hasOwn(pages,id) ? id : 'overview'
  const title = page==='overview' ? 'Macro overview' : pages[page]
  const dataResource = useResource('data.json',version)
  const data = dataResource.value
  const historyResource = useResource(['overview','markets'].includes(page)?'history.json':null, version)
  const noteResource = useResource(['overview','reports'].includes(page)?'llm_analysis.md':null,version)
  const date = data?.metadata.date
  const history = useMemo(()=>historyRows(historyResource.value || [],date),[historyResource.value,date])
  const note = useMemo(()=>parseNote(noteResource.value),[noteResource.value])
  const generated = stamp(data?.metadata.generated_at)
  const fresh = buildFreshnessStatus({generatedAt:generated})
  const refresh = ()=>setVersion(v=>v+1)
  const openGuide = ()=>setGuide(true)

  useEffect(()=>{
    const navigate = ()=>{setRoute(location.hash.slice(1)); window.scrollTo(0,0)}
    const check = ()=>{if(document.visibilityState==='visible') refresh()}
    const timer = setInterval(check,15*60*1000)
    window.addEventListener('hashchange',navigate)
    window.addEventListener('online',check)
    return ()=>{window.removeEventListener('hashchange',navigate);window.removeEventListener('online',check);clearInterval(timer)}
  },[])
  useEffect(()=>{document.title = title+' · MacroSignal'},[title])

  const props = {data, history, historyResource}
  return <>
    <a className="skip" href="#content" onClick={e=>{e.preventDefault();document.getElementById('content').focus()}}>Skip to content</a>
    <Header page={page} guide={openGuide}/>
    <main id="content" tabIndex="-1" className="wrap">
      <div className="page-title">
        <h1>{title}</h1>
        {data && <div className="toolbar">
          <div className="timestamp" title={fresh.ageLabel}>
            <i className={'status-dot '+(dataResource.error?'stale':fresh.tone)}/>
            {fresh.tone==='stale'?'Stale · ':fresh.tone==='aging'?'Aging · ':'Updated '}{dateLabel(date)}{generated && ' · '+generated.slice(11,16)+' UTC'}
            <button aria-label="Refresh data" title="Check for updates" className="icon-button" disabled={!!dataResource.loading} onClick={refresh}><RefreshCw size={15}/></button>
          </div>
          {page==='overview' && <a href="#reports/daily" className="button primary"><FileText size={16}/>Daily report</a>}
        </div>}
      </div>
      {(!data||dataResource.error) && <Retry label="the macro snapshot" resource={dataResource}/>}
      {data && history.length>0 && history.at(-1).date!==date && <p className="warning">Chart history ends on {dateLabel(history.at(-1).date)}. The snapshot is from {dateLabel(date)}.</p>}
      <PageBoundary key={route}>
        <Suspense fallback={<div role="status" className="placeholder">Loading {title}…</div>}>
          {page==='reports' ? <Reports snapshot={data?.metadata} mode={sub} requested={requested} note={note} noteResource={noteResource} version={version}/> :
            page==='research' ? <Research data={data} initialTab={sub}/> :
            data && (page==='markets' ? <Markets {...props} initial={sub}/> :
              page==='quality' ? <DataQuality data={data}/> :
                <Overview {...props} guide={openGuide} note={noteResource.error ? null : note}
                  brief={<EditorialReview data={data} note={note} failed={noteResource.error} pending={noteResource.loading}/>}/>)}
        </Suspense>
      </PageBoundary>
    </main>
    <footer className="wrap"><span>MacroSignal · Research only. No personalized investment advice.</span>
      <a href="#quality">Data sources <ArrowRight size={14}/></a></footer>
    {guide && <Guide onClose={()=>setGuide(false)}/>}
  </>
}
export default App
