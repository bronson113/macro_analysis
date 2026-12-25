import { lazy, Suspense, useId, useRef, useState } from 'react'
import {
  ArrowDown, ArrowUp, ArrowUpDown, ArrowUpRight, Building2, ChevronDown,
  ChevronRight, History, Layers, Newspaper, Search,
} from 'lucide-react'
import { getNextTabIndex } from '../utils/keyboardNavigation'
import { day, fmt, projections, stamp, words } from '../utils/market'
import { companyRows, missingReasons, newsItems, rows, sectorEvidence, sortCompanies } from '../utils/research'
import './research.css'

const Replay = lazy(() => import('./Replay'))

const tabs = [
  { id: 'news', label: 'News', icon: Newspaper, content: News },
  { id: 'sectors', label: 'Sectors', icon: Layers, content: Sectors },
  { id: 'stocks', label: 'Companies', icon: Building2, content: Companies },
  { id: 'replay', label: 'Replay', icon: History, content: Replay },
]

export default function Research({ data, initialTab = 'news' }) {
  const [selected, setSelected] = useState(Math.max(0, tabs.findIndex(t => t.id === initialTab)))
  const id = useId()
  const buttons = useRef([])
  const moveTab = event => {
    const next = getNextTabIndex({ key: event.key, currentIndex: selected, tabCount: tabs.length })
    if (next == null) return
    event.preventDefault()
    setSelected(next)
    buttons.current[next].focus()
  }
  return (
    <div className="research">
      <div className="research-tabs" role="tablist" aria-label="Research views" onKeyDown={moveTab}>
        {tabs.map(({ id: key, label, icon: Icon }, i) => (
          <button key={key} type="button" role="tab" id={id + key} aria-controls={id + i}
            ref={el => { buttons.current[i] = el }} onClick={() => setSelected(i)}
            aria-selected={selected === i} tabIndex={selected === i ? 0 : -1}>
            <Icon size={16} aria-hidden="true" />{label}
          </button>
        ))}
      </div>
      {tabs.map(({ id: key, content: View }, i) => (
        <div key={key} role="tabpanel" id={id + i} aria-labelledby={id + key} hidden={selected !== i}>
          {key === 'replay'
            ? selected === i && <Suspense fallback={<p role="status">Loading reviews…</p>}><View /></Suspense>
            : data && <View data={data} />}
        </div>
      ))}
    </div>
  )
}

function number(value, unit = '', signed = false) {
  if (!Number.isFinite(value)) return '—'
  const amount = value.toLocaleString('en-US', { maximumFractionDigits: 2, signDisplay: signed ? 'exceptZero' : 'auto' })
  return amount + unit
}

function Filters({ placeholder, query, setQuery, label, options, filter, setFilter }) {
  return (
    <div className="rs-filters">
      <label className="rs-search">
        <Search size={16} aria-hidden="true" />
        <input type="search" aria-label={placeholder} placeholder={placeholder}
          value={query} onChange={event => setQuery(event.target.value)} />
      </label>
      <select aria-label={label} value={filter} onChange={event => setFilter(event.target.value)}>
        <option value="">{label}</option>
        {options.map(option => <option key={option}>{option}</option>)}
      </select>
    </div>
  )
}

function Empty({ hasData, reset }) {
  return (
    <div className="rs-empty">
      <p>{hasData ? 'No matches for these filters.' : 'No records available for this report.'}</p>
      {!!hasData && <button className="button" onClick={reset}>Clear filters</button>}
    </div>
  )
}

const publicationTime = new Intl.DateTimeFormat('en-US', {
  timeZone: 'UTC', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
})

function News({ data }) {
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('')
  const articles = newsItems(data.recent_news_events, Date.parse(stamp(data.metadata?.generated_at)))
  const categories = [...new Set(articles.flatMap(item => [...item.categories]))].sort()
  const matches = articles.filter(item => (!filter || item.categories.has(filter))
    && [item.title, item.source, item.summary, ...item.categories, ...item.topics]
      .join(' ').toLowerCase().includes(query.trim().toLowerCase()))

  return (
    <section className="panel">
      <div className="rs-bar">
        <div>
          <h2>News feed <span role="status">{matches.length}</span></h2>
          <p className="muted">Official releases and macro coverage appear first.</p>
        </div>
        <Filters placeholder="Search news or sources" query={query} setQuery={setQuery}
          label="All categories" options={categories} filter={filter} setFilter={setFilter} />
      </div>
      {!matches.length && <Empty hasData={articles.length} reset={() => { setQuery(''); setFilter('') }} />}
      {matches.map(item => (
        <article className="rs-story" key={item.title}>
          <div className="rs-story-meta">
            <strong>{item.source || 'Source unavailable'}</strong>
            {Number.isFinite(item.published)
              ? <time dateTime={new Date(item.published).toISOString()}>{publicationTime.format(item.published)} UTC</time>
              : 'Publication date unknown'}
          </div>
          <div>
            <h3>{item.link
              ? <a href={item.link} target="_blank" rel="noopener noreferrer">{item.title}<ArrowUpRight size={17} /></a>
              : item.title}</h3>
            {item.summary && <p className="muted">{item.summary}</p>}
            <div className="rs-topics">
              {[...item.categories].map(category => (
                <button key={category} aria-pressed={category === filter}
                  onClick={() => setFilter(category === filter ? '' : category)}>{category}</button>
              ))}
              {[...item.topics].map(tag => <span key={tag}>{tag}</span>)}
            </div>
          </div>
        </article>
      ))}
    </section>
  )
}

const factorLabels = {
  macro_quadrant: 'Macro quadrant', liquidity: 'Reserve liquidity', credit: 'High-yield spread',
  valuation_percentile: 'Valuation percentile', real_yield: '10Y real yield', housing: 'Housing growth',
  data_quality: 'Input quality',
}
function factorValue(factor) {
  if (factor.quality !== 'current') return '—'
  if (typeof factor.observed_value === 'string') return factor.observed_value
  const suffix = { percent: '%', percent_yoy: '% YoY', bps: ' bp' }
  return number(factor.observed_value, suffix[factor.unit])
}

function Score({ sector }) {
  return <>Score {number(sector.score, '', true)} · Range {sector.score_range.map(n => number(n, '', true)).join(' to ')} · {number(sector.coverage_pct, '%')} coverage</>
}

function Ranking({ title, sectors, inspect }) {
  return (
    <div>
      <h3>{title}</h3>
      {sectors.map(item => {
        const lead = rows(item.factors).filter(f => f.quality === 'current' && Number.isFinite(f.contribution) && f.contribution !== 0)
          .sort((a, b) => Math.abs(b.contribution) - Math.abs(a.contribution)).slice(0, 2)
        return (
          <article key={item.sector_group}>
            <button className="rs-inspect" onClick={() => inspect(item.sector_group)}>
              {item.sector_group} · {item.posture}<ChevronDown size={16} />
            </button>
            <p><Score sector={item} /></p>
            {lead.map(f => <p key={f.factor_id}>{factorLabels[f.factor_id] || f.factor_id} {factorValue(f)} · {number(f.contribution, ' pts', true)} · {f.observed_at || 'Undated'}</p>)}
            {!lead.length && <p>No differentiating factor recorded.</p>}
            <p className="muted">{missingReasons(item)[0] || 'No missing inputs reported.'}</p>
          </article>
        )
      })}
    </div>
  )
}

function FactorDetails({ sector }) {
  return (
    <>
      <p className="rs-summary">
        <strong>{sector.posture}</strong> · <Score sector={sector} />
      </p>
      <div className="rs-factors" role="table" aria-label={sector.sector_group + ' factors'}>
        <div className="rs-heading" role="row">
          <span role="columnheader">Factor</span>
          <span role="columnheader">Observation</span>
          <span role="columnheader">Contribution</span>
        </div>
        {rows(sector.factors).map(f => (
          <div key={f.factor_id} role="row">
            <div role="rowheader">
              <strong>{factorLabels[f.factor_id] || f.factor_id}</strong>
              <small>{f.missing_reason || f.explanation}</small>
              <small>{String(f.source || 'Unknown source').replaceAll('_', ' ')} · {f.observed_at || 'Undated'}</small>
            </div>
            <span role="cell">{factorValue(f)}<small>{f.quality || 'Unavailable'}</small></span>
            <strong role="cell" className={f.contribution > 0 ? 'positive' : f.contribution < 0 ? 'negative' : ''}>
              {f.quality === 'current' ? number(f.contribution, '', true) : '—'}
            </strong>
          </div>
        ))}
      </div>
      {!rows(sector.factors).length && <p className="rs-summary">Factor details unavailable.</p>}
    </>
  )
}

function EvidenceLimits({ data }) {
  const { data_quality: quality = {}, consensus } = data.macro_regime || {}
  const reasons = new Set([...rows(quality.policy_reasons), ...rows(quality.liquidity_reasons), ...rows(quality.missing_inputs)]
    .filter(reason => typeof reason === 'string'))
  for (const source of rows(data.source_health)) {
    const name = words(source.fetch_key)
    if (source.status !== 'CURRENT' || String(source.is_stale).toLowerCase() === 'true') reasons.add(name + ' needs review')
    if (day(source.observation_time) > data.metadata?.date) reasons.add(name + ' has later observations excluded')
  }
  for (const item of projections({ ...consensus, metrics: rows(consensus?.metrics) })) {
    if (!item.level) reasons.add(item.label + ' consensus is ' + item.direction.toLowerCase())
  }
  return (
    <details className="rs-limits">
      <summary>Macro data quality · {words(quality.overall || quality.quality)} <ChevronDown size={16} /></summary>
      <ul>{[...reasons].map(reason => <li key={reason}>{reason}</li>)}</ul>
      <a className="link" href="#quality">Review sources and input dates <ArrowUpRight size={15} /></a>
    </details>
  )
}

function Sectors({ data }) {
  const [group, setGroup] = useState('')
  const picker = useRef(null)
  const inspect = name => {
    setGroup(name)
    picker.current.focus()
    picker.current.scrollIntoView({ block: 'center' })
  }
  const { sectors, spread, stronger, weaker } = sectorEvidence(data.evidence_assessments)
  const sector = sectors.find(s => s.sector_group === group) || sectors[0]
  const coverage = sectors.map(s => s.coverage_pct)
  const missing = new Map()
  for (const assessment of sectors) {
    for (const reason of new Set(missingReasons(assessment))) missing.set(reason, (missing.get(reason) || 0) + 1)
  }
  return (
    <>
      <section className="panel rs-coverage">
        <h2>Sector coverage</h2>
        <dl>
          <div><dt>Sectors assessed</dt><dd>{sectors.length}</dd></div>
          <div><dt>Factor coverage</dt><dd>{sector ? [number(Math.min(...coverage), '%'), number(Math.max(...coverage), '%')].join(' – ') : '—'}</dd></div>
          <div><dt>Score spread</dt><dd>{number(spread, ' pts')}</dd></div>
        </dl>
        {!!missing.size && <ul>{[...missing].map(([reason, count]) => (
          <li key={reason}>{reason} <span className="muted">({count} of {sectors.length})</span></li>
        ))}</ul>}
        <EvidenceLimits data={data} />
        {!stronger.length && <>
          <strong>No meaningful sector differentiation from current evidence.</strong>
          <p className="muted">Ranking requires a score spread of at least 4 points and at least one WATCH or AVOID assessment.</p>
        </>}
      </section>
      {!!stronger.length && (
        <section className="panel rs-coverage">
          <h2>Sector Evidence Ranking</h2>
          <p className="muted">Scores show relative research priority. Missing inputs widen the score range.</p>
          <div className="rs-ranking">
            <Ranking sectors={stronger} title="Stronger evidence" inspect={inspect} />
            <Ranking sectors={weaker} title="Weaker evidence" inspect={inspect} />
          </div>
        </section>
      )}
      {sector && (
        <section className="panel">
          <div className="rs-bar">
            <h2>Inspect sector evidence</h2>
            <select ref={picker} aria-label="Sector" value={sector.sector_group} onChange={event => setGroup(event.target.value)}>
              {sectors.map(s => <option key={s.sector_group}>{s.sector_group}</option>)}
            </select>
          </div>
          <FactorDetails sector={sector} />
        </section>
      )}
    </>
  )
}

const columns = [
  ['ticker', 'Ticker'], ['peer', 'Peer group'], ['price', 'Price'],
  ['forward_pe', 'Fwd P/E'], ['ev_ebitda', 'EV/EBITDA'], ['return_30d_pct', '30D return'],
]

function Company({ stock }) {
  const [expanded, setExpanded] = useState(false)
  const { ticker, name, peer, price, forward_pe, ev_ebitda, return_30d_pct: change, assessment } = stock
  const ToggleIcon = expanded ? ChevronDown : ChevronRight
  return (
    <>
      <tr className="rs-stock">
        <th scope="row">
          <button aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
            <ToggleIcon size={16} /><span>{ticker}<small>{name}</small></span>
          </button>
        </th>
        <td>{peer || '—'}</td>
        <td>{Number.isFinite(price) ? '$' + fmt(price) : '—'}</td>
        <td>{number(forward_pe, '×')}</td>
        <td>{number(ev_ebitda, '×')}</td>
        <td className={change > 0 ? 'positive' : change < 0 ? 'negative' : ''}>{fmt(change, 2, '%', true)}</td>
      </tr>
      {expanded && (
        <tr className="rs-company"><td colSpan={columns.length}>
          <strong>{stock.posture || 'Unassessed'} · {stock.relative_valuation_status || 'Comparison unavailable'}</strong>
          <p>{peer || 'Peer group unavailable'} · Forward P/E {number(forward_pe, '×')} · EV/EBITDA {number(ev_ebitda, '×')}</p>
          {rows(assessment?.evidence).filter(text => typeof text === 'string').map(text => <p key={text}>{text}</p>)}
          {assessment && missingReasons(assessment).map(reason => <p className="muted" key={reason}>{reason}</p>)}
          <a href={'https://finance.yahoo.com/quote/' + encodeURIComponent(ticker)} target="_blank" rel="noopener noreferrer">
            {ticker} on Yahoo Finance <ArrowUpRight size={15} />
          </a>
        </td></tr>
      )}
    </>
  )
}

function Companies({ data }) {
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('')
  const [sort, setSort] = useState({ field: 'ticker', ascending: true })
  const stocks = companyRows(data)
  const matches = stocks.filter(stock => (!filter || stock.posture === filter)
    && [stock.ticker, stock.name, stock.peer].join(' ').toLowerCase().includes(query.trim().toLowerCase()))
  const options = [...new Set(stocks.map(s => s.posture).filter(Boolean))]
  const missing = stocks.filter(stock => !rows(stock.assessment?.evidence).length).length
  return (
    <section className="panel">
      <div className="rs-bar">
        <h2>Company valuations <span role="status">{matches.length}</span></h2>
        <Filters placeholder="Ticker, name or group" query={query} setQuery={setQuery}
          label="All postures" options={options} filter={filter} setFilter={setFilter} />
      </div>
      {!!stocks.length && (
        <div className="rs-summary">
          <p>{missing} of {stocks.length} companies lack comparable evidence. {options.some(o => o !== 'NEUTRAL')
            ? 'Postures reflect historical peer comparisons. Current discounts and business risks need separate review.'
            : 'No company-level differentiation is supported.'}</p>
          <p className="muted">Select a ticker to inspect its valuation and missing evidence.</p>
        </div>
      )}
      {!matches.length ? <Empty hasData={stocks.length} reset={() => { setQuery(''); setFilter('') }} /> : (
        <table className="rs-prices" aria-label="Company valuations">
          <thead><tr>{columns.map(([field, title]) => {
            const active = sort.field === field
            const Arrow = active ? (sort.ascending ? ArrowUp : ArrowDown) : ArrowUpDown
            return (
              <th key={field} scope="col" aria-sort={active ? (sort.ascending ? 'ascending' : 'descending') : undefined}>
                <button onClick={() => setSort({ field, ascending: active ? !sort.ascending : field === 'ticker' || field === 'peer' })}>
                  {title}<Arrow size={13} aria-hidden="true" />
                </button>
              </th>
            )
          })}</tr></thead>
          <tbody>{sortCompanies(matches, sort.field, sort.ascending).map(s => <Company key={s.ticker} stock={s} />)}</tbody>
        </table>
      )}
    </section>
  )
}
