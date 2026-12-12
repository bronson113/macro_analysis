# Editorial Evidence Review — 2026-12-12

## Freshness and scope

[Scheduled run #140](https://github.com/bronson113/macro_analysis/actions/runs/48926170359) validated and deployed the December 12 report and payload (generated **03:41:14 UTC**). Both live files match [data revision `5c4ccd8`](https://github.com/bronson113/macro_analysis/commit/5c4ccd8c1fa16a67b60cc87b22db3e23ca579c86). The report date is the build date; the newest market observations are from December 11. This is a 3–12 month research review, not investment or tax advice.

## What the evidence says

- **Current state: neutral policy, scarce reserve liquidity, Situation 0 (no actionable macro quadrant).** December 10 effective fed funds at **4.140%**, October core PCE inflation at **3.261%** and the July-quarter [NY Fed HLW r-star](https://www.newyorkfed.org/research/policy/rstar) estimate at **1.094%** give a real-policy gap of **−0.215 pp**, within the ±0.50 pp neutral band. The December 9 aligned liquidity proxy was **$5,919.801B**, or **17.908% of GDP**, at the **18.8th percentile**. The 521-week sample runs December 2016–December 2, 2026 (P40 **19.992%**, median **20.721%**, P60 **21.354%** of GDP).
- **Momentum, not levels.** The policy gap is tightening over **30 days (+0.260 pp vs November 12)** and **90 days (+0.391 pp vs September 13)**. Normalized liquidity is improving over **30 days (+0.222 pp of GDP vs November 11)** and **90 days (+0.071 pp vs September 9)**. The comparison dates come from the matching payload, not the separately calculated dollar-change table.
- **NY Fed survey overlay.** The October [Survey of Market Expectations](https://www.newyorkfed.org/medialibrary/media/markets/survey/2026/oct-2026-data.xlsx), published November 19, points to **4.380%** for April 28, 2027 (tightening versus current DFF in the model), and **$6,802B** of Fed assets in Q4 2026 (expanding versus $6,743.107B). The balance-sheet result is not a forecast for Treasury cash, reverse repo or net reserve liquidity. Neither survey comparison changes Situation 0.

## Editorial interpretation

The liquidity rebound is real in the proxy but mostly reflects a lower Treasury cash balance. The aligned total rose **$127.569B** from December 2, of which **$121.640B** came from lower [Treasury cash at the Fed](https://fred.stlouisfed.org/data/WDTGAL). That is not evidence of QE. The [New York Fed Desk](https://www.newyorkfed.org/markets/domestic-market-operations/monetary-policy-implementation/treasury-securities/treasury-securities-operational-details) separately plans about **$10B** of reserve-management purchases and **$12.4B** of reinvestment over December 14–January 14. These are plans, not settled purchases or a same-day offset to Treasury settlement.

The December 10 selloff widened [high-yield spreads](https://fred.stlouisfed.org/data/BAMLH0A0HYM2) by **11 bp to 376 bp**, below the report’s 450 bp normal-band ceiling. [Broad investment grade](https://fred.stlouisfed.org/data/BAMLC0A0CM) widened **2 bp to 97 bp**, while the dashboard’s [AAA subset](https://fred.stlouisfed.org/data/BAMLC0A1CAAA) was flat at **48 bp**. [VIX](https://www.cboe.com/tradable-products/vix/) fell from **26.23 to 23.25** on December 11. That points to pressure in riskier credit and elevated equity hedging, not broad credit panic. The dashboard labels CNN’s 24.46 as Extreme Fear, but the vendor timestamp was not independently verified and its credit and volatility components should not be counted again as independent evidence.

**No meaningful sector differentiation from current evidence.** All 11 sector postures are `NEUTRAL`; scores range from −3 to +1, with overlapping [−10, +10] ranges and 57.1–71.4% coverage. The quadrant factor is missing in all 11. Six of 72 constituents remain `WATCH` (NVDA, CAT, CI, CVS, NKE, ORCL); at least one multiple lacks three valid peers for 21 names. NVDA’s current forward P/E and EV/EBITDA peer ratios are 0.60x and 0.49x, **30.4% and 32.5% below their reconstructed historical ratios**, not independent point-in-time confirmations. The [10-Q’s controls and unresolved shipment review](https://www.sec.gov/Archives/edgar/data/1045810/000104581026000101/nvda-20261025.htm) remain separate risks.

## Tensions, limits, and invalidation

Overall quality is `PARTIAL`: over the five matched sessions ending December 10, EFFR–IORB averaged **−1.0 bp** (pressure flag), while SOFR–IORB averaged **+0.8 bp** (below +10 bp). The window has only one post-hike session. The payload reports 47 sources current; the Shiller series failed and its **38.21** reading is carried from November 23, not fresh valuation evidence. November [headline CPI](https://www.bls.gov/news.release/cpi.nr0.htm) was **3.7%** year over year and core CPI **2.9%**; neither replaces October core PCE in the policy calculation.

## Research follow-up

Compare settled Desk purchases, Treasury cash and five fully post-hike funding prints before interpreting the liquidity rebound as durable. Check whether lower-rated credit keeps widening even if equity volatility recedes. For Oracle and Nike, use the upcoming earnings releases to test whether cash conversion and margins support their published peer-screen flags.
