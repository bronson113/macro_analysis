import {useEffect, useRef} from 'react'
import {X, RefreshCw, CircleAlert} from 'lucide-react'

export function Retry({resource, label}) {
  if (!resource.error) return <div role="status" className="placeholder">Loading {label}…</div>
  return <div className="placeholder" role="alert">
    <CircleAlert size={18}/> Couldn’t load {label}. {resource.value && 'Showing the previous copy.'}
    <button onClick={resource.retry} className="button"><RefreshCw size={14}/>Retry</button>
  </div>
}

export function Dialog({title, onClose, children, wide = false}) {
  const ref = useRef()
  useEffect(() => {
    const element = ref.current
    element.showModal()
    return () => element.close()
  }, [])
  return <dialog ref={ref} onCancel={onClose} onClick={e => { if (e.target === ref.current) onClose() }}
    className={wide ? 'wide' : ''} aria-label={title}>
    <div className="dialog-content">
      <div className="panel-head"><h2>{title}</h2><button className="icon-button" aria-label="Close" onClick={onClose}><X/></button></div>
      {children}
    </div>
  </dialog>
}

export function Guide({onClose}) {
  return <Dialog title="Macro guide" onClose={onClose}>
    <article className="prose">
      <p>Defiant Gatekeeper combines two current readings. They define a research hypothesis for the next three to twelve months.</p>
      <h3>Policy stance</h3>
      <p>Subtract annual core PCE inflation and the New York Fed’s estimated neutral real rate (r-star) from the effective fed funds rate. A gap above +0.50 percentage points is restrictive. Below −0.50 it is accommodative. Both boundaries are neutral.</p>
      <h3>Reserve liquidity</h3>
      <p>Subtract the Treasury’s cash balance and overnight reverse repos from Fed assets. Divide the weekly result by nominal GDP and compare with up to ten years of prior observations. The bottom 40% is scarce and the top 40% is abundant. This proxy alone cannot establish whether banks have ample reserves.</p>
      <table><thead><tr><th>Situation</th><th>Policy</th><th>Liquidity</th></tr></thead>
      <tbody>{[['Accommodative','Abundant'],['Accommodative','Scarce'],['Restrictive','Scarce'],['Restrictive','Abundant']].map(([a,b],i)=><tr key={i}><td>{i+1}</td><td>{a}</td><td>{b}</td></tr>)}</tbody></table>
      <p><b>Situation 0</b> means at least one level is neutral, core evidence is insufficient, or funding signals conflict with the readings. Momentum and survey expectations never select a situation.</p>
      <details>
        <summary>What to check when a level is neutral</summary>
        <p>Use these questions only when both measurements pass the quality checks. Resolve missing or conflicting evidence first.</p>
        <ul>
          <li><strong>Neutral policy, scarce proxy.</strong> Are funding pressures reaching borrowers through wider spreads or tighter loan terms?</li>
          <li><strong>Neutral policy, abundant proxy.</strong> Is credit easier to obtain, or did a temporary change in Treasury cash lift the proxy?</li>
          <li><strong>Both neutral.</strong> Do payrolls and credit spreads confirm a change in demand?</li>
          <li><strong>Restrictive policy, neutral proxy.</strong> Can firms refinance maturing debt without straining interest coverage?</li>
          <li><strong>Accommodative policy, neutral proxy.</strong> Are lower borrowing costs supporting investment and hiring?</li>
        </ul>
      </details>
      <h3>Reading the charts</h3>
      <p>Market cards compare the first and last snapshots over three months. A basis point (bp) is 0.01 percentage points (pp). Each chart line has its own vertical scale. The daily liquidity chart combines the latest available components, which may have different dates.</p>
      <p>Sector and stock labels indicate what deserves closer research. Valuation, credit, earnings, and tax costs can all change the interpretation.</p>
      <a href="https://github.com/bronson113/macro_analysis/blob/master/.agents/skills/defiant-gatekeeper-macro-news-analysis/SKILL.md" target="_blank" rel="noreferrer">Read the complete methodology ↗</a>
    </article>
  </Dialog>
}
