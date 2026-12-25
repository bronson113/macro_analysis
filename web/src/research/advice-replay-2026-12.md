# What happened after the published calls?

**July 27 to December 24, 2026 · Frozen historical simulation**

The July energy call beat the S&P 500 ETF. Entering in three steps returned **7.43%** against **0.49%** for SPY. It also suffered an **18.65%** drawdown. The automated stock screen lagged SPY by **2.06 percentage points**. All estimated alpha intervals include zero. This record is too short to establish an investing edge.

The reports never specified a complete portfolio. Each row below models a separate use of the research. Combining them would count some exposures twice. These results are hypothetical, include trading costs and exclude personal taxes.

## Following the original sector calls

| Published idea and simulated entry | Start | Net return | SPY | Alpha, bp/day | Beta | Worst drawdown |
|---|---|---:|---:|---:|---:|---:|
| Automated · XLE and XLF equally | Jul 27 | +3.44% | +0.73% | +2.23 | 0.339 | −13.18% |
| Editorial · XLE in three steps | Jul 28 | +7.43% | +0.49% | +6.59 | 0.125 | −18.65% |
| Editorial · XLE in one step | Jul 28 | +9.09% | +0.49% | +8.06 | 0.115 | −18.65% |
| Mechanical stock WATCH basket | Aug 24 | −4.55% | −2.49% | +2.21 | 1.586 | −22.17% |

The [July 27 automated report](https://github.com/bronson113/macro_analysis/blob/57d1c53/web/public/latest_report.md) favored adding energy and financials. The [July 28 editorial](https://github.com/bronson113/macro_analysis/blob/1cd762f/web/public/llm_analysis.md) held back on banks because credit quality and funding were uncertain. It proposed staged energy exposure. The model assigns one third to XLE on July 28, two thirds on [July 29](https://github.com/bronson113/macro_analysis/blob/dfa4ac2/web/public/llm_analysis.md), then the full sleeve on [July 30](https://github.com/bronson113/macro_analysis/blob/ef82205/web/public/llm_analysis.md), keeping the balance in the short Treasury bill ETF BIL. The number and size of steps are assumptions. Starting on the same July 28 close, the automated pair would have returned 3.56%.

The [July 31 change to HOLD](https://github.com/bronson113/macro_analysis/blob/351a9ee/web/public/llm_analysis.md) stopped additions. Neither stream later gave an explicit exit for the ETFs it had favored adding. Each result therefore depends largely on a single July decision. The staged simulation gained 19.71% over its first 63 sessions, then gave back much of that lead. Low beta did little to protect against sector-specific losses.

**What about reductions?** No opening positions were recorded. A reader retaining the industrials and discretionary ETFs in equal weights after the July 28 editorial would have earned −0.09% gross against SPY's +0.49%. The individual results diverged, with XLI down 6.47% and XLY up 6.28%. After the [July 31 automated technology reduction](https://github.com/bronson113/macro_analysis/blob/e37b162/web/public/latest_report.md), XLK lost 4.19% against SPY's 0.34% loss. These are opportunity costs. No short positions or avoided losses are credited to the portfolios.

## How much did Situation 0 matter?

The macro report also listed sectors as hypotheses, sometimes in conflict with its own explicit calls. This separate experiment follows **only** that list. It starts equally in energy, financials and industrials, moves to financials and BIL on July 31, then to [staples and healthcare on August 17](https://github.com/bronson113/macro_analysis/blob/dc898ee/web/public/latest_report.md). The first neutral report appeared on [September 26](https://github.com/bronson113/macro_analysis/blob/e3a9666/web/public/latest_report.md). September 28 was the first market close available.

| Assumption from September 28 | Full-period net | SPY | Alpha, bp/day | Beta | Worst drawdown |
|---|---:|---:|---:|---:|---:|
| Keep the existing XLP and XLV holdings | +8.52% | +0.73% | +6.72 | 0.211 | −6.01% |
| Switch to BIL | +1.43% | +0.73% | −0.02 | 0.051 | −5.08% |
| Switch to SPY | −2.55% | +0.73% | −3.13 | 0.887 | −13.32% |

That **11.06 percentage point** spread between keeping the two sectors and switching to SPY comes from one assumed response to one transition. From September 28 to December 24, staples rose 9.27%, healthcare rose 6.39% and SPY lost 3.00% before trading costs. The report gave no instruction to choose any of those paths. Choosing the winning response after observing the outcome would bias the test.

## What the stock screen captured

All **968 sector assessments across 88 dates** in the [August–December ledger](https://github.com/bronson113/macro_analysis/blob/3e5a0e1/data/signal_assessments.csv) were NEUTRAL. They supply no unique portfolio alpha or beta. A separate company screen did change. For example, the [August 31 editorial](https://github.com/bronson113/macro_analysis/blob/837b911/web/public/llm_analysis.md) declined to promote a mechanically flagged stock.

The stock experiment follows the published WATCH list anyway, starting with CEG, NKE and VST after the [August 22 weekend update](https://github.com/bronson113/macro_analysis/blob/b774303/web/public/latest_report.md). It checks 76 usable snapshots against their corresponding reports. Thirteen names appeared over time. On [October 5](https://github.com/bronson113/macro_analysis/blob/1967ad3/web/public/latest_report.md) all 72 companies lost relative valuation coverage, so the last valid weekend update remained in force.

Twenty-eight portfolio settings including entry traded 16.14 times portfolio value, counting purchases and sales. This turned a 2.99% gross loss into a 4.55% net loss. At 25 bp per side the loss reaches 6.83%. With a beta of 1.586 during a falling market, the screen can have positive estimated alpha and still lose more than SPY. Its 22.17% drawdown was almost twice SPY's 11.62%.

## How much confidence to place in these numbers

[Single-factor Jensen's alpha](https://www.cfainstitute.org/sites/default/files/-/media/documents/book/rf-publication/2013/rf-v2013-n4-1-pdf.pdf) is the intercept of daily portfolio returns above BIL regressed on SPY returns above BIL. Beta is the slope. A basis point is 0.01 percentage point. Daily alpha differs from the cumulative gap to SPY. [BIL](https://www.ssga.com/us/en/individual/etfs/state-street-spdr-bloomberg-1-3-month-t-bill-etf-bil) approximates a short bill return and can fluctuate. A single market factor leaves sector, style and concentration risk unexplained.

| Simulation | Daily returns | Approximate 95% alpha interval, bp/day | First 63 sessions vs SPY | Net if one session later |
|---|---:|---:|---:|---:|
| Automated calls | 106 | −18.24 to +22.71 | +5.87 pp | +3.56% |
| Editorial staged | 105 | −27.64 to +40.82 | +16.15 pp | +6.23% |
| Editorial immediate | 105 | −26.33 to +42.45 | +18.00 pp | +7.08% |
| Hypotheses, keep sectors | 106 | −10.34 to +23.78 | +3.57 pp | +7.55% |
| Hypotheses, move to BIL | 106 | −7.93 to +7.89 | −2.32 pp | +0.09% |
| Hypotheses, move to SPY | 106 | −13.43 to +7.17 | −3.35 pp | −3.64% |
| Stock screen | 86 | −24.16 to +28.58 | −6.77 pp | −3.74% |

Intervals use a normal approximation with Newey–West standard errors, five lags and a degrees-of-freedom adjustment. They do not account for choosing portfolio rules retrospectively. One extra session changes both the entry date and matched SPY return. The first 63 sessions approximate the low end of the skill's 3–12 month horizon. The 126- and 252-session windows are incomplete. The [existing research evaluator](https://github.com/bronson113/macro_analysis/blob/3e5a0e1/outcome_evaluation.py) requires 365 elapsed days and at least 30 directed observations. The sector evidence falls short on both counts.

## Reproduce the simulation

- The [replay code](https://github.com/bronson113/macro_analysis/blob/master/scripts/replay_advice.py) reads 112 automated and 48 editorial publication commits through [December 24](https://github.com/bronson113/macro_analysis/commit/3e5a0e18df9a87dc8f8297e676fbb860e3337024). Earlier dashboard previews are excluded. Each decision uses the last applicable publication strictly before the [US close](https://www.nyse.com/trade/hours-calendars) with a 15-minute delay after commit. Git time approximates availability. Revisions after the close move to the next session. A missed report leaves existing positions in place.
- Only explicit ETF BUY / ACCUMULATE and SELL / TRIM rows change the direct portfolio. The [original definitions](https://github.com/bronson113/macro_analysis/blob/b6164ab/.agents/skills/defiant-gatekeeper-macro-news-analysis/SKILL.md) treat selective interest as constituent research. Unmapped themes and discretionary watchlists are excluded. With no starting portfolio, reductions can only remove held names. Unchanged holdings drift between changes. The macro list and stock screen reset to equal weights when membership changes.
- The [frozen price panel](https://github.com/bronson113/macro_analysis/blob/master/scripts/fixtures/sector_adjusted_close_2026.csv) contains dividend-adjusted close indices normalized to 100 on July 1. The [download script](https://github.com/bronson113/macro_analysis/blob/master/scripts/fixtures/sector_prices.py) checks all 26 symbols against Yahoo Finance adjusted prices. These refreshed histories are used only for realized returns. The simulation charges 10 bp per dollar bought or sold, including entry and both sides of switches. Positions are marked at the last close without a forced sale. SPY is a gross buy-and-hold comparison. Taxes, spreads beyond the cost assumption and account-specific restrictions are unmodeled.

The [July 27 automated deployment](https://github.com/bronson113/macro_analysis/actions/runs/30244084011/job/89907245484), [July 28 editorial deployment](https://github.com/bronson113/macro_analysis/actions/runs/30354421443/job/90259187181) and [September 26 neutral report](https://github.com/bronson113/macro_analysis/actions/runs/36226228999/job/108360689234) completed before their modeled entries. The exact time each reader could see them is unknown.

From a full Git checkout with the repository dependencies installed, run the following commands. The detailed output includes commit IDs, dates, weights, daily returns and mature horizons.

```sh
python -m scripts.replay_advice --details
python -m scripts.replay_advice --extra-session
python -m scripts.replay_advice --cost-bp 25
```
