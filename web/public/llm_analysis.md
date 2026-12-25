# Editorial Evidence Review — 2026-12-24

## Freshness and scope

[Scheduled build #149](https://github.com/bronson113/macro_analysis/actions/runs/51633850621) succeeded. The December 24 [report](https://macro-analysis.bronson113.org/latest_report.md) and [payload](https://macro-analysis.bronson113.org/data.json), generated at 17:26:01 UTC, match [revision 969990a](https://github.com/bronson113/macro_analysis/commit/969990ab87b4837ddd19b12937a0734681b709d6) byte for byte. Market prices precede the shortened U.S. session close; the weekly liquidity anchor remains December 16 and Shiller P/E is stale. This review uses a 3–12 month, tax-aware research horizon, not personalized investment advice.

## What the evidence says

**Current State.** Policy remains **NEUTRAL**: December 22 DFF 4.140% less November core PCE inflation 3.413% and Q3 HLW r-star 1.094% gives a **−0.367 pp** gap within ±0.50 pp (real policy rate +0.727 pp; 111 historical observations from September 2017 to November 2026). The new DFF observation has not changed the level. Reserve liquidity remains **SCARCE**: December 16 Fed assets $6,749.679B minus TGA $924.399B and same-date ON RRP $9.871B gives $5,815.409B. At revised Q3 GDP $33,067.806B the ratio is **17.586%**, percentile 14.2; P40/median/P60 19.983/20.714/21.355% across 520 weeks (December 28, 2016–December 9, 2026). These two levels select **Situation 0**, no actionable macro quadrant.

The report's separate dollar proxy declined from $5,825.02B to $5,823.86B because December 23 daily RRP rose to $1.415B from $0.262B on December 22. Assets and TGA did not move in that calculation; the roughly $1.15B change is **mixed-date**, not a new weekly reserve drain. [FRED](https://fred.stlouisfed.org/series/RRPONTSYD) added December 24 RRP ($0.850B) at 19:02 UTC, after the automated snapshot; replacing the daily row alone would increase the mixed-date estimate by $0.565B without refreshing the weekly anchor. Neither observation changes the published aligned level.

**Momentum.** Detailed JSON dates, not the Markdown renderer's N/A:

| Overlay | 30 days | 90 days |
| :--- | :--- | :--- |
| Policy gap | +0.260 pp, TIGHTENING (Nov 24) | +0.027 pp, STABLE (Sep 25) |
| Reserve liquidity / GDP | −0.101 pp, DETERIORATING (Nov 18) | +0.047 pp, STABLE (Sep 23) |

**Market Consensus.** October 14 [NY Fed SME](https://www.newyorkfed.org/medialibrary/media/markets/survey/2026/oct-2026-data.xlsx), published November 19, implies 4.380% on April 28, 2027 (+24 bp, TIGHTENING). The payload's EXPANDING Fed-assets overlay ($6,802B, Q4 2026) is only a one-month horizon, outside the skill's 3–9 month selection window. Eligible balance-sheet consensus is therefore unavailable; the survey is not a forecast of TGA, RRP, or net liquidity. Neither overlay changes Situation 0.

## Editorial interpretation

- **Funding pressure is modest but persistent.** Published five-business-day means (December 16–22) are EFFR–IORB −1 bp and SOFR–IORB +2.4 bp: one pressure flag, not two. The separately checked [NY Fed December 23 rates](https://www.newyorkfed.org/markets/reference-rates/sofr) show EFFR 4.14%, SOFR 4.19% and SOFR 99th percentile 4.27%, versus IORB 4.15%. The +12 bp tail is not the +10 bp five-day mean threshold; holiday demand may affect tails. Watch persistence after the holiday rather than inferring a new reserve drain.
- **Credit and volatility do not corroborate panic.** HY OAS narrowed to 355 bp (December 23), versus 358 bp December 22 and 389 bp December 16; AAA OAS 47 bp is not the entire IG index. ANFCI −0.443 (December 18), 10Y real yield proxy +2.85%, 10Y–2Y +17 bp and pre-close VIX 14.96 indicate lower hedging demand without removing real-rate/valuation pressure. [Cboe historical series](https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv) confirms December 23 close 15.68; the December 24 vendor close of 14.82 is not yet in that official file. CNN 54.49, with no independently verified observation timestamp, is insufficient to establish extreme greed. A holiday session is not proof of durable risk appetite.
- **Labor and inflation remain mixed rather than recessionary.** [December 23 Labor Department release](https://www.dol.gov/ui/data.pdf?release=20261223#page=1) reports seasonally adjusted initial claims unchanged at 181,000 for the week ending December 19, four-week mean 184,500 (down 2,500), and continuing insured unemployment 1.652M for December 12. These do not corroborate a sudden labor break; the payload's November unemployment rate is still 4.0%. [November PCE](https://www.bea.gov/index.php/news/2026/personal-income-and-outlays-november-2026) core +0.2% monthly and +3.4% annual (rounded), and [Q3 GDP third estimate](https://www.bea.gov/index.php/news/2026/gdp-third-estimate-industries-corporate-profits-state-gdp-and-state-personal-income-3rd) real GDP +4.3% annualized, continue to complicate a simple easing narrative. Claims are not the unemployment rate, and a single holiday week merits caution.
- **Taiwan rebounded, but the reversal is incomplete.** [December 24 TAIEX](https://www.twse.com.tw/exchangeReport/MI_INDEX?response=html&type=IND) +2.06% to 38,040.02, recovering about 55% of the previous day's decline; electronics +2.42%, components +4.15%, ex-electronics +0.75%. Regular cash turnover NT$573.23B versus NT$708.11B yesterday; 651 stocks rose and 321 fell. Foreign cash net buying NT$25.30B ([TWSE](https://www.twse.com.tw/fund/BFI82U?dayDate=&response=html), excluding blocks/foreign dealers) coexisted with foreign standard TX net short open interest increasing from 98,603 to 99,484 ([TAIFEX](https://www.taifex.com.tw/cht/3/futContractsDate)); that does not prove the same traders hedged. Registered-resident November jobless rate [DGBAS](https://www.stat.gov.tw/News_Content.aspx?n=2706&s=236955) fell to 3.31% unadjusted but seasonally adjusted 3.33% was unchanged. The economy's strong semiconductor output and weaker ex-auto retail are distinct from this partial price recovery. Taiwan cash and futures exchanges close December 25; don't interpret the absence of a new print as calm or a reversal.
- **No meaningful sector differentiation from current evidence.** All 11 sectors remain NEUTRAL (scores −3 to +1, ranges [−10,+10], coverage 57.1–71.4%); the macro quadrant and input-quality factors remain missing, with some valuation percentiles unavailable. Five of 72 constituents retain WATCH, 20 lack comparable peers. NVDA's FPE/EVE cohort-relative ratios 0.627x/0.452x are 26.5%/34.6% below reconstructed historical medians, slightly narrower than yesterday; NKE's 1.272x/0.673x are 24.9%/29.0% below its historical relationships, but its present FPE exceeds current peers. CAT, CI and CVS satisfy the historical EVE threshold (21.4%, 21.0%, 22.7% discounts), not both metrics. Unchanged WATCH membership and smaller discounts do not establish a newly corroborated outlier. Earnings, structural risks, leverage and taxes remain distinct questions.

## Tensions, limits, and invalidation

Overall quality is PARTIAL (policy OK; liquidity PARTIAL on the single EFFR-IORB flag). Eight-day-old **aligned** assets/TGA/RRP and the raw daily RRP age of one day are different measures: the latest daily RRP passes the engine's seven-day raw-input gate, but the normalized estimate still belongs to December 16. The GDP economic date is 176 days old. The engine excluded later IORB observations (source-health records through December 28; selected date December 24); zero reported ages for policy/funding refer to availability rather than necessarily same-day economic observations. The [Fed holiday calendar](https://www.federalreserve.gov/newsevents/2026-december.htm) delays H.4.1 until December 28 21:30 UTC (December 29 05:30 Taiwan). Do not call today's aligned estimate a fresh weekly reading; reassess the classification if required raw inputs fail freshness, and withhold the quadrant if a second funding flag appears.

Shiller P/E 38.21 is carried from November 23 after a connection refusal. The current source-health records no longer show yesterday's three news-feed failures; news tags still cannot establish directional evidence. Historical multiple relationships use past prices scaled against current multiples/share inputs rather than independently archived analyst estimates. Credit breadth and funding persistence should corroborate volatility before drawing a market-wide sentiment conclusion.

## Research follow-up

- Verify the next H.4.1 weekly asset/TGA and aligned RRP dates; separate daily RRP changes and revised GDP denominators from actual weekly liquidity flows.
- Track post-holiday rate distributions and cross-market credit/breadth; 4.27% SOFR tail is a distinct statistic, not a second flag.
- Look for the December SME release and supported 3–9 month asset horizon. Recheck earnings and cash conversion for constituent WATCH names without altering the deterministic assessments.

<!-- snapshot: 2026-12-24T17:26:01.138235 -->

## Highlights

- **Policy stays neutral** The real policy gap is −0.37 percentage points, still inside the model’s neutral band.
- **Liquidity remains scarce** The weekly reserve proxy sits near the 14th percentile, with one funding pressure flag.
- **Credit stress eases** High-yield spreads narrowed to 355 bp from 389 bp on December 16 as volatility fell.
