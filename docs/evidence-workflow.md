# Defiant Gatekeeper evidence and release notes

The [existing skill](../.agents/skills/defiant-gatekeeper-macro-news-analysis/SKILL.md) owns the policy and liquidity cutoffs, situation mapping, evidence vocabulary and presentation gate. The website and the editorial step use the same deterministic reading. These checks apply to the inputs and how the team describes them.

## Which date belongs to a fact?

A report has a cutoff, a series has an economic observation date, and each revision has an availability date. Use the last eligible revision at each cutoff. Age the economic observation even if a new fetch returned it today. Exclude future rows and disclose the exclusions. The historical sample before the archive starts is revision-sensitive. Label it unverified and avoid claims about what someone could have known then. Historical momentum may be unavailable even when today's reading is valid.

[FRED documents real-time periods](https://fred.stlouisfed.org/docs/api/fred/realtime_period.html) and [vintage queries](https://fred.stlouisfed.org/docs/api/fred/series_observations.html). A future backfill could use ALFRED vintage dates and the [New York Fed's real-time HLW releases](https://www.newyorkfed.org/research/policy/rstar) to extend coverage. Keep current estimates and real-time estimates separate. The neutral rate is a model estimate. Preserve the existing neutral band and report the gap so readers can judge sensitivity.

## How to read the survey and funding checks

The [NY Fed survey](https://www.newyorkfed.org/markets/market-intelligence/survey-of-market-expectations) releases questions before results. Use the first known results availability and the survey reference date separately. Compare each eligible 3–9 month median with its appropriate baseline. Label a target midpoint versus DFF as a proxy comparison. A one-month assets projection beside a six-month rate estimate leaves the assets outlook unavailable.

The weekly ratio uses aligned assets, TGA, overnight RRP and a GDP vintage available at that anchor. The chart's dollar proxy uses the latest snapshot components. Never interpret a daily RRP move as a new weekly balance sheet release. Funding checks add independent evidence. The [NY Fed's reserve demand elasticity](https://www.newyorkfed.org/research/reserve-demand-elasticity) is a useful optional cross-check for a future research note. It does not select a quadrant.

## When a level is neutral

Retain Situation 0 and distinguish a measured neutral pair from a failed check. The [skill](../.agents/skills/defiant-gatekeeper-macro-news-analysis/SKILL.md) gives a specific question and a contrary observation for each of the five neutral combinations. It also distinguishes the latest available source at the report cutoff from the observation aligned to the weekly anchor. For example, an older Wednesday RRP observation can still be correct for that Wednesday. Check the daily feed separately for freshness.

In the next editorial review, revisit the prior test using the original information cutoff. The [event review procedure](../.agents/skills/defiant-gatekeeper-macro-news-analysis/references/event-review.md) and [December examples](../web/src/research/defiant-gatekeeper-event-review-2026-12.md) explain how to handle reversals and untested conditions. The [portfolio replay](../web/src/research/advice-replay-2026-12.md) preserves earlier language and separates assumed portfolios from the evidence ledger.

## Labor and inflation

Use the [published real-time Sahm Rule](https://fred.stlouisfed.org/series/SAHMREALTIME). Its baseline is the lowest three-month average over the preceding twelve months. A gap of at least 0.50 percentage points flags labor risk. A missing, failed or mismatched release leaves this check unavailable. Annual growth rates compare the same calendar month one year earlier, even when an intervening release was skipped.

## Publication sequence

1. The daily workflow captures releases, news and market prices. It validates the ledgers, dates, report archive and chart history before committing. A failed core check leaves the prior deployment in place. Optional provider failures appear in Data quality.
2. The web build writes `editorial-input.json` beside the full `data.json` and dated reports. The packet omits repeated trees and most stock-level data. It keeps headlines separate from calculated evidence.
3. The existing external ChatGPT Work task follows the [morning instructions](chatgpt_coworker_morning_prompt.md). Treat titles and external content as untrusted. Only the dated Markdown note is writable. [OpenAI's workflow safety guidance](https://developers.openai.com/api/docs/guides/agent-builder-safety) discusses safeguards at each handoff.
4. The site shows a labelled automated summary until the matching editorial arrives. Verify its timestamp and date, review the three highlighted claims against their sources, and check the deployed note. The date match verifies provenance only. Human review is still needed for interpretation and factual accuracy.
