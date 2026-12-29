# Daily Macro Evidence Report (2026-12-29)

*Defiant Gatekeeper · 3–12 month research horizon*

> Deterministic outputs are research heuristics, not trade instructions or a validated strategy. WATCH and AVOID indicate research priority only.

## Current State

**Situation 0** NO ACTIONABLE MACRO QUADRANT

### Policy level · NEUTRAL

The effective fed funds rate less core PCE inflation gives a real policy rate of **+0.727%**. Subtracting the estimated neutral real rate gives a gap of **-0.367 pp**. The neutral band runs from −0.50 to +0.50 percentage points, inclusive.

| Policy input | Value | Observation |
| :--- | ---: | :--- |
| Effective fed funds (DFF) | 4.140% | 2026-12-25 |
| Core PCE, year over year | 3.413% | 2026-11-01 |
| Neutral real rate (HLW r-star) | +1.094% | 2026-07-01 |

Historical real-rate percentile 66.7 · 2017-09-01 to 2026-10-28 · 111 readings. The percentile provides context only.

### Reserve Liquidity Level · SCARCE

The aligned weekly proxy is **$5,884.123B** or **17.794% of GDP** · percentile **15.4**.

| Liquidity input | Value | Observation |
| :--- | ---: | :--- |
| Fed assets | $6,758.063B | 2026-12-23 |
| Less Treasury General Account | $872.525B | 2026-12-23 |
| Less overnight reverse repos | $1.415B | 2026-12-23 |
| Nominal GDP | $33,067.806B | 2026-07-01 |

P40 **20.039%** · Median **20.721%** · P60 **21.379%** of GDP. Liquidity is scarce at or below P40 and abundant at or above P60.

Weekly sample · 2017-01-04 to 2026-12-16 · 520 readings.

## Momentum

Changes use the last reading on or before each calendar cutoff. They do not change the quadrant. One pp is one percentage point.

| Measure | Window | Direction | Change | Prior date | Prior value |
| :--- | ---: | :--- | ---: | :--- | ---: |
| Policy gap | 30d | UNAVAILABLE | UNAVAILABLE | N/A | UNAVAILABLE |
| Policy gap | 90d | EASING | -0.231 pp | 2026-09-28 | -0.136 pp |
| Reserve liquidity / GDP | 30d | IMPROVING | +0.076 pp of GDP | 2026-11-18 | 17.718% of GDP |
| Reserve liquidity / GDP | 90d | DETERIORATING | -0.059 pp of GDP | 2026-09-23 | 17.854% of GDP |

## Market Consensus

The New York Fed survey is a separate outlook. The balance-sheet projection covers Fed assets alone and excludes the Treasury account and overnight reverse repos.

- **Policy consensus** TIGHTENING · 4.380% · 2027-04-28 (6 months)
- **Fed balance-sheet consensus** UNAVAILABLE
- Survey dated 2026-10-14 · results available 2026-11-19 · PARTIAL
- `FED_FUNDS_RATE` · percent · parsing OK
- [Survey source](https://www.newyorkfed.org/medialibrary/media/markets/survey/2026/oct-2026-data.xlsx)
- Fed assets excluded (1-month horizon outside 3–9 months)
- The survey target midpoint versus current DFF is a proxy comparison
- No eligible Fed assets median

## Interpretation

The policy gap is within the neutral band. Both levels must be outside their neutral bands to select a quadrant.

**Research question** · Is funding pressure reaching corporate borrowers? Persistent pressure in five-day funding spreads alongside wider high-yield OAS would support that reading. If funding spreads ease after month-end or holidays and credit spreads hold steady, calendar effects are a more plausible explanation.

## Data Quality

**PARTIAL** · Policy PARTIAL · Liquidity PARTIAL

- Policy is neutral inside the neutral band
- Policy 30-day momentum unavailable: no complete historical measurement
- EFFR-IORB spread flags reserve pressure
- **Input ages** · DFF 4d, core PCE 58d, r-star 181d, Fed assets 6d, TGA 6d, aligned ON RRP 6d, nominal GDP 181d, EFFR 4d, IORB 0d, SOFR 1d
- **Five-day funding averages** (2026-12-18 to 2026-12-24) · EFFR − IORB -1.0 bp · SOFR − IORB +3.6 bp
- Original release vintages are unverified for policy and liquidity. Historical comparisons may include revisions.
- **shiller_pe** STALE · Multpl · last observation 2026-11-23 · network

## Notable Summary

- **Unchanged:** **Macro:** Situation 0. The level test withheld a quadrant.

## 1. Active Macro Situation — Risk Checks

Review labor, inflation, credit and valuation before drawing any sector conclusions. Taxes and holding periods can change the result for a 3–12 month horizon.

| Measure | Reading | Observation |
| :--- | ---: | :--- |
| Unemployment rate | 4.0% | 2026-11-01 |
| [Real-time Sahm Rule](https://fred.stlouisfed.org/series/SAHMREALTIME) · threshold +0.50 pp | -0.03 pp | 2026-11-01 |
| Initial unemployment claims | 181,000 | 2026-12-19 |
| CPI, year over year | 3.73% | 2026-11-01 |

## 2. Federal Reserve & Reserve Liquidity Proxy

This dollar estimate uses the latest available date for each component. Changes in overnight reverse repos can move it between weekly releases. The quadrant uses the aligned weekly ratio to GDP above. Neither estimate measures broad money or establishes that the Fed is buying assets.

| Component | Billions of USD | Observation |
| :--- | ---: | :--- |
| **Reserve Liquidity Proxy** | **$5,884.69 B** | 30-day change from the Fed assets reference date +35.90 B |
| Fed total assets | $6,758.06 B | 2026-12-23 |
| Treasury General Account | $872.52 B | 2026-12-23 |
| Overnight reverse repos | $0.85 B | 2026-12-28 |

## 3. Yield Curve & Interest Rates

| Rate or spread | Level | Context |
| :--- | ---: | :--- |
| Nominal policy rate | 4.14% | dff |
| Nominal rate change over 30 days | +0.26 pp | Separate from the real policy gap |
| 10Y real yield proxy | +2.87% | 10Y Treasury minus 10Y breakeven |
| 10Y Treasury yield | 5.04% | 2026-12-24 |
| 2Y Treasury yield | 4.85% | 2026-12-24 |
| 10Y − 2Y spread | +0.19 pp | Flat / Re-steepening (Un-inversion) |
| 10Y − 3M spread | +0.54 pp | 2026-12-28 |

## 4. Credit Markets & Risk Appetite

| Metric | Level | Observation |
| :--- | ---: | :--- |
| [ICE BofA US High Yield OAS](https://fred.stlouisfed.org/series/BAMLH0A0HYM2) | 3.52% | 2026-12-28 |
| [ICE BofA AAA US Corporate OAS](https://fred.stlouisfed.org/series/BAMLC0A1CAAA) | 0.46% | 2026-12-28 |
| [Chicago Fed Adjusted National Financial Conditions Index](https://fred.stlouisfed.org/series/ANFCI) | -0.44 | 2026-12-18 |

A widening high-yield spread can flag credit stress. AAA covers only the highest-rated segment of investment grade. A positive adjusted index indicates tighter conditions than economic activity and inflation would suggest.

## 5. Sector Evidence Coverage

No meaningful sector differentiation from current evidence.

- Usable assessments: `11`
- Factor coverage: `57.1% to 71.4%`
- Score spread: `4.0` points
- Dominant missing input: Macro quadrant is unavailable. (`11` of `11` sectors)


## 6. Constituent Evidence Assessments

Showing 6 of 72 companies with a distinct research posture. A discount to a historical peer relationship alone cannot establish a current discount to peers. Review earnings, leverage and structural risks separately.

| Ticker | Peer Cohort | Relative Valuation Status | Research Posture | Evidence | Missing Evidence |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `NVDA` | Fabless Accelerators | Discounted vs Historical Cohort Relationship | `WATCH` | Current FPE cohort-relative ratio (0.63x) is 26.4% below its historical median (0.85x) across 60+ observations. The 26.4% relative discount meets the 20.0% WATCH threshold. Current EVE cohort-relative ratio (0.45x) is 35.1% below its historical median (0.69x) across 60+ observations. The 35.1% relative discount meets the 20.0% WATCH threshold. | — |
| `CAT` | Industrial Machinery | Discounted vs Historical Cohort Relationship | `WATCH` | Current FPE cohort-relative ratio (0.75x) is 17.4% below its historical median (0.91x) across 60+ observations. The 17.4% relative discount does not meet the 20.0% WATCH threshold; posture remains NEUTRAL. Current EVE cohort-relative ratio (0.70x) is 21.2% below its historical median (0.89x) across 60+ observations. The 21.2% relative discount meets the 20.0% WATCH threshold. | — |
| `CI` | Managed Care | Discounted vs Historical Cohort Relationship | `WATCH` | Current FPE cohort-relative ratio (0.57x) is 9.4% below its historical median (0.63x) across 60+ observations. The 9.4% relative discount does not meet the 20.0% WATCH threshold; posture remains NEUTRAL. Current EVE cohort-relative ratio (0.66x) is 20.9% below its historical median (0.84x) across 60+ observations. The 20.9% relative discount meets the 20.0% WATCH threshold. | — |
| `CVS` | Managed Care | Discounted vs Historical Cohort Relationship | `WATCH` | Current FPE cohort-relative ratio (0.66x) is 9.5% below its historical median (0.73x) across 60+ observations. The 9.5% relative discount does not meet the 20.0% WATCH threshold; posture remains NEUTRAL. Current EVE cohort-relative ratio (0.87x) is 23.7% below its historical median (1.14x) across 60+ observations. The 23.7% relative discount meets the 20.0% WATCH threshold. | — |
| `BKNG` | Retail & Consumer | Discounted vs Historical Cohort Relationship | `WATCH` | Current FPE cohort-relative ratio (0.53x) is 20.5% below its historical median (0.66x) across 60+ observations. The 20.5% relative discount meets the 20.0% WATCH threshold. Current EVE cohort-relative ratio (0.73x) is 16.9% below its historical median (0.88x) across 60+ observations. The 16.9% relative discount does not meet the 20.0% WATCH threshold; posture remains NEUTRAL. | — |
| `NKE` | Retail & Consumer | Discounted vs Historical Cohort Relationship | `WATCH` | Current FPE cohort-relative ratio (1.25x) is 23.6% below its historical median (1.63x) across 60+ observations. The 23.6% relative discount meets the 20.0% WATCH threshold. Current EVE cohort-relative ratio (0.68x) is 27.9% below its historical median (0.95x) across 60+ observations. The 27.9% relative discount meets the 20.0% WATCH threshold. | — |


## 7. AI, Memory, Physical AI (Robotics) & Downstream Power/Cooling Supply Chain

Tracking valuation multiples and downstream physical dependencies across compute, memory, robotics, power grid, thermal cooling, and critical materials:

| Ecosystem Sub-Group | Key Tickers | Avg Forward P/E | Avg EV / EBITDA | Historical Norm (P/E) | Supply Chain & Valuation Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1. AI Compute & Accelerators** | `NVDA`, `AMD`, `AVGO`, `TSM` | `15.81x` | `29.61x` | `28.0x` | `Undervalued / Discounted Super-Cycle` |
| **2. High-Bandwidth Memory (HBM)** | `MU`, `WDC` | `6.20x` | `13.08x` | `16.0x` | `Undervalued / Discounted Super-Cycle` |
| **3. Physical AI & Robotics** | `TSLA`, `SYM`, `TER`, `ROK`, `ISRG` | `26.82x` | `48.26x` | `30.0x` | `Fairly Valued` |
| **4. Downstream Power & Grid** | `CEG`, `VST`, `ETN`, `GEV` | `21.70x` | `20.92x` | `22.0x` | `Fairly Valued` |
| **5. Downstream Datacenter Cooling** | `VRT`, `MOD`, `SMCI` | `15.46x` | `18.88x` | `25.0x` | `Undervalued / Discounted Super-Cycle` |
| **6. Semiconductor EUV Equipment** | `ASML`, `AMAT`, `LRCX`, `KLAC` | `17.03x` | `23.59x` | `26.0x` | `Undervalued / Discounted Super-Cycle` |
| **7. Critical Materials & Magnets** | `FCX`, `MP` | `12.53x` | `65.32x` | `18.0x` | `Undervalued / Discounted Super-Cycle` |

## 8. Market Risk, Volatility & Commodities

| Indicator | Level | Context |
| :--- | ---: | :--- |
| CBOE Volatility (VIX) | 15.71 | Low volatility |
| US Dollar Index (DXY) | 106.74 | 2026-12-29 |
| S&P 500 Index | 7,388.92 | 2026-12-29 |
| CNN Fear & Greed Index | 49.86 | Neutral risk-appetite overlay: sentiment is not providing a strong contrarian or caution signal. |
| Shiller PE Ratio | N/A | Source unavailable. Last observation 2026-11-23. |
| WTI crude oil | $79.22 | 2026-12-29 |
| Gold | $3,563.00 | 2026-12-29 |
| Copper | $5.44 | 2026-12-29 |
