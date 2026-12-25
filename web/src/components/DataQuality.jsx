import { useState } from 'react'
import {
  Activity, ChevronLeft, ChevronRight, Database, Download, History, Search, ShieldCheck,
} from 'lucide-react'
import { dateLabel, day, fmt, projections, stamp, validDate, words } from '../utils/market'
import './quality.css'

// Source keys can differ from the weekly observations selected by the regime.
const inputs = [
  ['dff', 'Fed funds (DFF)', '%', 7],
  ['core_pce', 'Core PCE index', '', 100],
  ['rstar', 'HLW r-star', '%', 270],
  ['fed_assets', 'Fed assets', 'M', 14, 'fed_total_assets'],
  ['tga', 'Treasury account', 'M', 14, 'tga_balance'],
  ['rrp', 'ON RRP', 'B', 7, 'reverse_repo'],
  ['nominal_gdp', 'Nominal GDP', 'B', 240],
  ['effr', 'EFFR', '%', 7],
  ['iorb', 'IORB', '%', 7],
  ['sofr', 'SOFR', '%', 7],
]
const sourceNames = {
  ...Object.fromEntries(inputs.map(([key, label, , , source]) => [source || key, label])),
  nyfed_sme: 'Market expectations survey', vix: 'VIX', dxy: 'US Dollar Index', sp500: 'S&P 500',
  sahm_realtime: 'Real-time Sahm Rule', shiller_pe: 'Shiller P/E', cpi: 'CPI', cnn_fear_greed_index: 'Fear & Greed Index',
  invest_grade_oas: 'AAA corporate spread', high_yield_oas: 'High-yield spread', chicago_fed_nfci: 'Chicago Fed ANFCI',
  spread_10y_2y: '10Y − 2Y spread', spread_10y_3m: '10Y − 3M spread',
  treasury_10y: '10Y Treasury', treasury_2y: '2Y Treasury', treasury_3m: '3M Treasury',
  breakeven_10y: '10Y breakeven', breakeven_5y: '5Y breakeven',
}
const list = value => Array.isArray(value) ? value : []
const rating = value => value === 'OK' ? 'OK' : words(value)
const age = (asOf, date) => validDate(date) && validDate(asOf) ? (Date.parse(asOf) - Date.parse(date)) / 86400000 : null
const valueLabel = (n, unit) => {
  if (!Number.isFinite(n)) return '—'
  if (unit === 'M' || unit === 'B') return '$' + fmt(unit === 'M' ? n / 1000 : n, 3, 'B')
  return fmt(n, 3, unit)
}

function sourceRows(data, asOf) {
  return list(data.source_health).filter(r => r?.fetch_key).map(record => {
    const { fetch_key: key, status, is_stale: stale, observation_time: date } = record
    const name = String(key).split(':').at(-1)
    const label = sourceNames[key] || (String(key).startsWith('bellwether:') ? name.toUpperCase() : words(name))
    const isStale = ['true', '1', 'yes'].includes(String(stale).toLowerCase())
    const failed = status !== 'CURRENT' || isStale
    const future = age(asOf, day(date)) < 0
    const group = failed ? 'issue' : future ? 'future' : 'current'
    const badge = failed ? (status === 'CURRENT' ? 'Stale' : words(status)) : future ? 'Future date' : 'Current'
    return { ...record, label, group, badge, fetched: stamp(record.fetch_time), future, isStale }
  }).sort((a, b) => {
    const order = { issue: 0, future: 1, current: 2 }
    return order[a.group] - order[b.group] || a.label.localeCompare(b.label)
  })
}

const pageSize = 12

function SourceTable({ sources }) {
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('')
  const [page, setPage] = useState(0)
  const matches = sources.filter(row => (!filter || row.group === filter) &&
    [row.label, row.source, row.fetch_key, row.error_category, row.message, row.badge, row.isStale ? 'stale' : ''].join(' ').toLowerCase().includes(query.trim().toLowerCase()))
  const current = Math.min(page, Math.max(0, Math.ceil(matches.length / pageSize) - 1))
  const start = current * pageSize
  const end = Math.min(start + pageSize, matches.length)
  return (
    <section className="panel dq-sources">
      <header>
        <h2>Source health</h2>
        <div className="dq-tools">
          <label><Search size={16} aria-hidden="true" />
            <input type="search" aria-label="Search sources" placeholder="Search sources" value={query}
              onChange={e => { setQuery(e.target.value); setPage(0) }} />
          </label>
          <select aria-label="Filter by source status" value={filter} onChange={e => { setFilter(e.target.value); setPage(0) }}>
            <option value="">All statuses</option>
            <option value="issue">Needs review</option>
            <option value="future">Future dates</option>
            <option value="current">Current</option>
          </select>
        </div>
      </header>
      <p className="dq-note">Status reflects the latest fetch. The report uses only observations available by its cutoff.</p>
      <table aria-label="Source health">
        <thead><tr><th scope="col">Series</th><th scope="col">Status</th><th scope="col">Latest date</th><th scope="col">Fetched (UTC)</th></tr></thead>
        <tbody>{matches.slice(start, end).map(row => (
          <tr key={row.fetch_key}>
            <th scope="row">
              {row.label}
              <small>{row.source} · {row.fetch_key}</small>
              {(row.message || row.error_category) && <details>
                <summary>{row.error_category ? words(row.error_category) + ' details' : 'Fetch details'}</summary>
                <p>{row.message || 'No further details recorded.'}</p>
              </details>}
            </th>
            <td><span className={'dq-badge dq-' + row.group}>{row.badge}</span>
              {row.isStale && row.status !== 'CURRENT' && <small>Stale data</small>}
            </td>
            <td data-label="Latest date">{row.observation_time ? dateLabel(row.observation_time) : '—'}</td>
            <td data-label="Fetched (UTC)">{row.fetched ? <time dateTime={row.fetched}>{dateLabel(row.fetched)} <small>{row.fetched.slice(11, 19)}</small></time> : '—'}</td>
          </tr>
        ))}</tbody>
      </table>
      <div className="dq-pages">
        <span role="status">{matches.length ? `${start + 1}–${end} of ${matches.length} sources` : sources.length ? 'No matching sources.' : 'Source health is unavailable.'}</span>
        {matches.length > pageSize && <>
          <button className="button" aria-label="Previous sources" disabled={!current} onClick={() => setPage(current-1)}><ChevronLeft size={16} /></button>
          <button className="button" aria-label="Next sources" disabled={end >= matches.length} onClick={() => setPage(current+1)}><ChevronRight size={16} /></button>
        </>}
        {!matches.length && !!sources.length && <button className="button" onClick={() => { setFilter(''); setQuery('') }}>Clear filters</button>}
      </div>
    </section>
  )
}

function Funding({ liquidity }) {
  const dates = list(liquidity.corroboration_dates)
  return <section className="panel dq-checks">
    <h2>Funding pressure</h2>
    <p>Five-business-day averages{dates.length === 5 && ' · ' + dateLabel(dates[0]) + ' – ' + dateLabel(dates.at(-1))}</p>
    {[['effr', '−2'], ['sofr', '+10']].map(([key, limit]) => {
      const value = liquidity[key + '_iorb_spread_bp']
      const pressure = liquidity[key + '_iorb_pressure']
      const checked = Number.isFinite(value) && typeof pressure === 'boolean'
      return <div className="dq-spread" key={key}>
        <div>{key.toUpperCase()} − IORB<small>Flag at ≥ {limit} bp</small></div>
        <strong>{fmt(value, 1, ' bp', true)}</strong>
        <span className={'dq-badge dq-' + (!checked ? 'unknown' : pressure ? 'future' : 'current')}>
          {!checked ? 'Unavailable' : pressure ? 'Flagged' : 'Clear'}
        </span>
      </div>
    })}
    <p>One flag lowers the quality rating. Two flags withhold the quadrant.</p>
  </section>
}

function InputDates({ data, asOf, policy, liquidity, sources }) {
  const excluded = { ...policy.future_rows_excluded, ...liquidity.future_rows_excluded }
  return <section className="panel dq-checks">
    <h2>Selected observations</h2>
    <p>Age in calendar days on {dateLabel(asOf)}. Limits apply to the latest eligible inputs. The weekly calculation aligns liquidity inputs to the Fed balance sheet.</p>
    <table aria-label="Selected observations and age limits">
      <thead><tr><th scope="col">Input</th><th scope="col">Value</th><th scope="col">Age / limit</th></tr></thead>
      <tbody>{inputs.map(([key, label, unit, limit, source = key]) => {
        const selected = policy[key + '_observation'] || liquidity[key + '_observation']
        const date = day(selected?.date)
        const days = age(asOf, date)
        const raw = data.macro_quantitative?.[source]
        const latest = day(raw?.date || sources.find(row => row.fetch_key === source)?.observation_time)
        const newer = validDate(latest) && latest > date
        const future = latest > asOf || excluded[key] > 0
        return <tr key={key}>
          <th scope="row">{label}<small>{dateLabel(date)}</small>
            {future && <small>{excluded[key] ? excluded[key] + (excluded[key] === 1 ? ' future row' : ' future rows') + ' excluded' : 'Later date excluded'}</small>}
          </th>
          <td>{valueLabel(selected?.value, unit)}
            {newer && latest <= asOf && <small>Latest {valueLabel(raw?.value, unit)}<br/>{dateLabel(latest)}</small>}
          </td>
          <td>{days === null ? '—' : days < 0 ? 'Future' : days + 'd'} / {limit}d
            {newer && latest <= asOf && <small>Latest {age(asOf, latest)}d</small>}
          </td>
        </tr>
      })}</tbody>
    </table>
  </section>
}

function HistoryChecks({ policy, liquidity, consensus }) {
  const unverified = [policy, liquidity].some(item => item.history_vintage_status !== 'VINTAGE_DATED')
  const missing = projections(consensus).filter(row => !row.level)
  return <section className="panel dq-checks">
    <h2>History and limitations</h2>
    {[['Policy', policy], ['Liquidity', liquidity]].map(([name, item]) => (
      <p key={name}><b>{name} · {fmt(item.history_count, 0)} observations</b><br />{dateLabel(item.history_start)} – {dateLabel(item.history_end)}</p>
    ))}
    {unverified && <p>Some historical publication dates are unverified. Revisions may affect comparisons with earlier readings.</p>}
    {missing.map(row => <p key={row.label}>{row.label} consensus is {row.direction.toLowerCase()}. The survey requires a three- to nine-month horizon.</p>)}
    <div className="dq-downloads">
      {[['data', 'Snapshot'], ['history', 'History']].map(([file, name]) => (
        <a key={file} className="button" href={import.meta.env.BASE_URL + file + '.json'} download><Download size={15} />{name} JSON</a>
      ))}
    </div>
  </section>
}

export default function DataQuality({ data }) {
  const regime = data.macro_regime || {}
  const policy = regime.policy || regime.current_state?.policy_measurement || {}
  const liquidity = regime.liquidity || regime.current_state?.liquidity_measurement || {}
  const quality = regime.data_quality || {}
  const asOf = day(data.metadata?.date)
  const sources = sourceRows(data, asOf)
  const failed = sources.filter(s => s.group === 'issue').length
  const future = sources.filter(s => s.future).length
  const reasons = [...new Set([...list(quality.policy_reasons), ...list(quality.liquidity_reasons), ...list(quality.missing_inputs), ...list(quality.reasons)])]
  const metrics = [
    [ShieldCheck, 'Overall quality', rating(quality.overall || quality.quality), 'Policy ' + rating(policy.quality) + ' · Liquidity ' + rating(liquidity.quality)],
    [Database, 'Successful fetches', sources.length ? (sources.length - failed) + ' / ' + sources.length : '—', sources.length ? failed + (failed === 1 ? ' feed needs review' : ' feeds need review') : 'No fetch records'],
    [Activity, 'Future dates', sources.length ? future : '—', 'Feeds beyond the cutoff'],
    [History, 'Liquidity history', fmt(liquidity.history_count, 0, ' weeks'), 'Minimum 200 weeks over 5 years'],
  ]
  return <div className="dq">
    <section className="panel dq-summary" aria-label="Quality summary">
      <dl>{metrics.map(([Icon, label, value, detail]) => <div key={label}>
        <dt><Icon size={17} aria-hidden="true" />{label}</dt>
        <dd>{value}<small>{detail}</small></dd>
      </div>)}</dl>
      {!!reasons.length && <p>{reasons.join(' · ')}</p>}
    </section>
    <div className="dq-grid">
      <SourceTable sources={sources} />
      <div className="dq-audit">
        <Funding liquidity={liquidity} />
        <InputDates data={data} asOf={asOf} policy={policy} liquidity={liquidity} sources={sources} />
        <HistoryChecks policy={policy} liquidity={liquidity} consensus={regime.consensus || {}} />
      </div>
    </div>
  </div>
}
