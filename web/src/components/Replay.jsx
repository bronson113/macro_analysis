import { useState } from 'react'
import MarkdownContent from './MarkdownComponents'
import portfolio from '../research/advice-replay-2026-12.md?raw'
import events from '../research/defiant-gatekeeper-event-review-2026-12.md?raw'

export default function Replay() {
  const [review, setReview] = useState('portfolio')
  return (
    <section className="panel rs-replay">
      <div className="rs-bar">
        <h2>Historical reviews</h2>
        <select aria-label="Historical review" value={review} onChange={e => setReview(e.target.value)}>
          <option value="portfolio">Portfolio replay</option>
          <option value="events">Event review</option>
        </select>
      </div>
      <article key={review} className="prose">
        <MarkdownContent content={review === 'portfolio' ? portfolio : events} />
      </article>
    </section>
  )
}
