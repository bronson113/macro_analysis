import {useState} from 'react'
import {ArrowLeftRight, ArrowUpRight} from 'lucide-react'
import {series, reading, dateLabel, fmt} from '../utils/market'
import MarketChart from './MarketChart'
import {Retry} from './Common'

const pairs = {sp500:'net_liquidity', treasury_10y:'treasury_2y', dxy:'vix', vix:'high_yield_oas', cpi_yoy:'policy_rate', fed_assets:'tga'}
const other = {
  gold: ['Gold', '$'], crude_oil: ['WTI crude', '$'], copper: ['Copper', '$'], unemployment_rate: ['Unemployment', '%'],
  cpi: ['CPI index'], breakeven_5y:['5Y breakeven','%'], shiller_pe:['Shiller P/E','×'], invest_grade_oas:['AAA spread','%'],
  chicago_fed_nfci:['Adjusted NFCI'], cnn_fear_greed_index:['Fear & Greed Index'],
}
const field = {fed_total_assets:'fed_assets', tga_balance:'tga', reverse_repo:'rrp'}

export default function Markets({data, history, historyResource, initial}) {
  const first = Object.hasOwn(series, initial) ? initial : 'sp500'
  const [[a,b],setPair] = useState([first,pairs[first] || ''])
  const metrics = [a,b].filter(Boolean)
  function selector(i) {
    return <select aria-label={i?'Comparison series':'Main series'} value={i?b:a}
      onChange={({target:{value}})=>setPair(i?[a,value]:[value,b===value?a:b])}>
      {!!i && <option value="">No comparison</option>}
      {Object.entries(series).map(([key,[label]])=><option disabled={!!i && key===a} value={key} key={key}>{label}</option>)}
    </select>
  }
  return <div className="markets">
    <div className="selectors">{selector(0)}<button className="icon-button" title="Swap series" aria-label="Swap series" disabled={!b} onClick={()=>setPair([b,a])}><ArrowLeftRight size={17}/></button>{selector(1)}</div>
    {historyResource.error && <Retry label="history" resource={historyResource}/>}
    {historyResource.value && <MarketChart history={history} metrics={metrics} title={metrics.map(k=>series[k][0]).join(' vs. ')}/>}
    <section className="panel indicators">
      <div className="panel-head"><h2>Latest indicators</h2><span className="muted">By observation date</span></div>
      <div>{Object.entries(data.macro_quantitative).map(([key,item])=>{
        const metric = field[key] || key
        const [label,unit] = series[metric] || other[metric] || [key.replaceAll('_',' ')]
        const n = item?.value
        const v = Number.isFinite(n) && item.unit==='millions' ? n/1000 : n
        const value = series[metric] ? reading(metric,v) : unit==='$' && Number.isFinite(v) ? '$'+fmt(v) : fmt(v,2,unit)
        const status = data.source_health?.find(h=>h.fetch_key===key)
        const stale = status && (status.is_stale || status.status!=='CURRENT')
        const Tag = series[metric] ? 'button' : 'div'
        return <Tag className="indicator" key={key} onClick={Tag==='button'?()=>{setPair([metric,pairs[metric]||'']);window.scrollTo(0,0)}:undefined}>
          <span>{label}{Tag==='button' && <ArrowUpRight size={15}/>}</span><b>{value}</b>
          <small>{dateLabel(item?.date)} {stale && <em className="negative">· Stale</em>}</small>
        </Tag>
      })}</div>
    </section>
  </div>
}
