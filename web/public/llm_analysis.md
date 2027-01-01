# Editorial Evidence Review — 2027-01-01
<!-- snapshot: 2027-01-01T18:27:19.142159+00:00 -->

[Scheduled build #155](https://github.com/bronson113/macro_analysis/actions/runs/53180325161) succeeded; live report and payload match [0925687](https://github.com/bronson113/macro_analysis/commit/0925687314ec627fe429b831167eb28001fe1ecc). The Dec 30 weekly liquidity anchor is now incorporated. Compared with the Dec 31 capture, mixed-date liquidity falls $81.77B, S&P 500 rises 33.51 points to 7,265.61 and VIX falls 1.55 to 17.69. These equity differences compare an intraday capture with the Dec 31 close, not separate session returns; Jan 1 is a U.S. market holiday. HY OAS is unchanged at 356 bp (Dec 30). Conditional, tax-aware 3–12 month research, not personalized investment advice.

## Current State

**NEUTRAL policy:** DFF 4.140% (Dec 30) minus November core PCE inflation 3.413% gives real policy 0.727%; less Q3 HLW r-star 1.094% gives **−0.367 pp**, inside the ±0.50 pp band. Historical real-rate percentile 66.7 (111 readings, Sep 2017–Oct 2026), context only.

**SCARCE reserve liquidity:** Dec 30 aligned assets $6,750.637B − TGA $925.189B − ON RRP $0.600B = **$5,824.848B, 17.615% of GDP**, percentile 12.9 (previous 15.4). P40/median/P60 20.037/20.721/21.373%; 521 weeks Jan 4, 2017–Dec 23, 2026. Denominator $33,067.806B is Q3 GDP, [released Dec 23](https://www.bea.gov/news/2026/gdp-third-estimate-industries-corporate-profits-state-gdp-and-state-personal-income-3rd). Historical vintages remain unverified. **Situation 0** because policy is neutral.

As verified in [Dec 31 H.4.1](https://www.federalreserve.gov/releases/h41/20261231/), the aligned proxy declines $59.275B from Dec 23: TGA +$52.664B, assets −$7.426B, RRP −$0.815B. The mixed-date estimate $5,803.17B additionally reflects daily RRP of $22.276B on Dec 31, not the weekly $0.600B. Treasury cash accumulation is the largest driver of the aligned decline. Neither proxy measures broad money or establishes QE. Actual Wednesday reserve balances $2,954.369B are a distinct series.

## Momentum

| Overlay | 30 days | 90 days |
| :--- | :--- | :--- |
| Policy gap | UNAVAILABLE (no complete historical measurement) | −0.231 pp, EASING (Oct 1, −0.136) |
| Reserve liquidity/GDP | −0.103 pp, DETERIORATING (Nov 18, 17.718%) | −0.035 pp, STABLE (Sep 30, 17.650%) |

The 30-day liquidity reading reverses from +0.076 pp and the 90-day reading moves from +0.144 pp to STABLE as the weekly anchor advances. This time there is an actual new aligned observation, not just a cutoff change. Neither overlay changes the level classification.

## Market Consensus

The December [NY Fed SME workbook](https://www.newyorkfed.org/medialibrary/media/markets/survey/2026/dec-2026-data.xlsx) independently confirms the median modal federal funds target midpoint of 4.380% for June 9, 2027: +24 bp versus current DFF, TIGHTENING proxy, the same projected level at a later eligible target than October's April 28. Survey distributed Nov 24, due Nov 30; pipeline records results available Jan 1. The [published results](https://www.newyorkfed.org/medialibrary/media/markets/survey/2026/dec-2026-sme-results.pdf) and workbook are accessible; exact upload time is not independently established. Fed balance-sheet consensus **UNAVAILABLE**: the next total-assets projection is approximately 12 months from the survey, outside the 3–9 month gate. Monthly reserve-management purchase amounts are flows, not total asset levels. Neither overlay changes the quadrant.

## Interpretation

**Funding versus borrowers:** Prior test remains open. The Dec 23–30 five-business-day averages are EFFR–IORB −1.0 bp and SOFR–IORB +5.8 bp versus the original Dec 21–28 −1.0/+4.4 bp. [NY Fed EFFR](https://markets.newyorkfed.org/api/rates/unsecured/effr/last/5.json) and [SOFR](https://markets.newyorkfed.org/api/rates/secured/sofr/last/5.json) agree: EFFR 4.14% throughout, SOFR 4.19/4.22/4.22/4.21/4.20%, IORB 4.15%. One pressure flag persists, not a two-flag conflict; the secured average remains below +10 bp. The Dec 31 trade-date rates are not yet published.

The [NY Fed year-end repo operations](https://www.newyorkfed.org/markets/desk-operations/repo) accepted $20.5B on Dec 31 morning at 4.25% ($20B Treasuries, $0.5B MBS), zero afternoon; [ON RRP](https://markets.newyorkfed.org/api/rp/reverserepo/propositions/search.json?startDate=12/31/2026&endDate=12/31/2026) rose to $22.276B. Both mature Jan 4. Repo uptake is below the $74.6B 2025 year-end comparison ([NY Fed annual report](https://www.newyorkfed.org/medialibrary/media/markets/omo/omo2025-pdf.pdf#page=29)); this is context, not a permanent threshold or proof of ample reserves. Different counterparties can borrow and park cash simultaneously.

[HY OAS](https://fred.stlouisfed.org/series/BAMLH0A0HYM2) 356 bp (Dec 30) remains below 389 Dec 16, though above 351 Dec 29; AAA 46 bp and ANFCI −0.477 (Dec 25) do not yet corroborate broad stress. Direct HY CSV retrieval was unavailable today, so date and value are from the published snapshot. [Cboe VIX](https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv) confirms Dec 31 close 17.69, versus 16.82 Dec 30; intraday high 19.47. CNN 40.69 has an unverified vendor timestamp and is not an independent panic vote. [DOL](https://www.dol.gov/index.php/newsroom/releases?agency=39&state=All&topic=All&year=all) claims 188,000 for Dec 26 (+6,000 from revised 182,000), November unemployment 4.0% and [Sahm −0.03 pp](https://fred.stlouisfed.org/series/SAHMREALTIME) do not independently confirm worsening labor stress.

Rates are a different warning: the payload's Dec 30 nominal 10Y/2Y 5.06/4.83% and real 10Y proxy 2.86% lag the Dec 31 observation. [Treasury's official nominal curve](https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml?data=daily_treasury_yield_curve&field_tdr_date_value_month=202612) confirms Dec 31 10Y 5.21%, 2Y 4.98% (both +15 bp, spread unchanged +23 bp); its [real curve](https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml?data=daily_treasury_real_yield_curve&field_tdr_date_value_month=202612) reports real 10Y 3.01%, up 11 bp from 2.90%. This separate dated evidence suggests stronger duration/refinancing headwinds, not necessarily widening credit spreads, and does not replace the payload's rates or assessments.

**AI financing** Year-end 10Y yields rose, but the latest credit spread is below its Dec 18 baseline; no newly verified order cancellations establish broad financing-driven delays.

Against the Dec 18 baseline, snapshot HY OAS 365 → 356 bp (Dec 30, −9), 10Y Treasury 498 → 506 bp (Dec 30, +8; official Dec 31 521 bp, +23), 5Y breakeven 213 → 222 bp (Dec 31, +9). Five-year inflation compensation cannot be subtracted from a ten-year yield. The [Dec 30 FOMC minutes](https://www.federalreserve.gov/monetarypolicy/fomcminutes20261209.htm) record some reconsideration of marginal projects given financing costs, alongside investment already underway or permitted. [Raylan Dec 28 8-K](https://www.sec.gov/Archives/edgar/data/1083301/000162828026081321/wulf-20261228.htm) confirms $5.25B borrowing at 97.5% of face, 10.25% coupon; funding is not delivery. [Micron Dec 17 results](https://www.sec.gov/Archives/edgar/data/723125/000072312526000042/a2027q1ex991-pressrelease.htm) imply +6.9% sequential revenue at guidance midpoint after +17.3%; [Oracle Dec 14 statement](https://www.sec.gov/Archives/edgar/data/1341439/000119312526495937/orcl-ex99_1.htm) excludes existing-debt refinancing. No subsequent material delay identified in those issuers' latest SEC indexes. Selectivity remains plausible, generalized order cuts unconfirmed. Recheck actual postponements, supplier orders and persistent spread widening Jan 8.

No meaningful sector differentiation from current evidence.

All 11 sectors NEUTRAL, scores −3 to +1, ranges [−10,+10], coverage 57.1–71.4%; macro quadrant missing for all. Five of 72 constituents remain WATCH: NVDA (26.7% FPE/35.6% EVE discounts to historical cohort relationships), CAT (21.0% EVE), CVS (23.5% EVE), BKNG (21.6% FPE), NKE (25.3% FPE/29.4% EVE). No change of posture. The historical series reconstructs ratios from current multiples scaled by past relative prices; two metrics share the price input and cannot independently corroborate fundamentals. BKNG's broad Retail & Consumer comparison is not a close travel-platform cohort; [Q3 earnings](https://www.bookingholdings.com/wp-content/uploads/2026/11/Q3-26-BKNG-Earnings-Release-Final.pdf) and [10-Q](https://www.sec.gov/Archives/edgar/data/1075531/000107553126000045/bkng-20260930.htm) show earnings growth but debt exceeding cash. Thirty constituents have missing evidence, 21 lack three valid comparable peers in at least one metric. No new independently corroborated outlier; outcome evaluation INSUFFICIENT_SAMPLE.

## Data Quality

PARTIAL overall and both axes. DFF/core PCE/r-star/GDP ages 2/61/184/184 days; aligned assets/TGA/RRP two days, daily RRP one day. EFFR/IORB/SOFR ages 2/0/2 days. Three future IORB rows excluded; valid Jan 1 IORB remains. Historical vintages UNVERIFIED; policy 30-day momentum unavailable; Shiller P/E unavailable (Nov 23 observation, network error). One EFFR pressure flag, not a two-flag conflict. Separate Treasury rates corroborate the Dec 31 curve spread but not the older individual yields. Holiday observations do not constitute a new trading session.

**Next check:** Jan 5 after Dec 31 trade-date SOFR/EFFR publish Jan 4 at 13:00/14:00 UTC. Compare with the Dec 21–28 baseline −1.0/+4.4 bp and HY 351 bp Dec 29; persistent secured funding pressure plus wider HY would support transmission to corporate borrowers. Normalization with steady credit after settlement weakens it. Review Jan 4 facility usage and the refreshed nominal and real curves rather than extrapolating year-end movements.

## Highlights
- **Neutral policy persists** The gap remains −0.367 pp; the 30-day policy overlay is unavailable.
- **Reserve proxy deteriorates** The Dec 30 aligned proxy fell $59.3B, primarily from higher Treasury cash.
- **Long yields rise at year-end** Dec 31 official 10Y hit 5.21%, but the latest HY spread is still below its Dec 18 baseline.
