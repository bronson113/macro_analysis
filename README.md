# MacroSignal

This repository contains an automated framework designed to track, analyze, and report on macro-economic indicators (via FRED), market prices (via Yahoo Finance), and market sentiment. It synthesizes this data into a comprehensive snapshot of the liquidity, yield curve, and credit regimes, generating daily Markdown reports and a terminal dashboard.

> Deterministic outputs are research heuristics, not trade instructions or a validated strategy. WATCH and AVOID indicate research priority only.

## Website and publishing

[MacroSignal](https://macro-analysis.bronson113.org/) serves the daily dashboard, interactive market charts, news, company and sector research, dated reports and source checks. The [web setup](web/README.md) covers local development and Chromium tests.

The weekday GitHub Action runs at 10:30 UTC. Manual runs use the same validation. Code and editorial pushes build the static site from the last published ledgers without re-running the scraper. The existing external ChatGPT Work task reads the [morning instructions](docs/chatgpt_coworker_morning_prompt.md) and the [Defiant Gatekeeper skill](.agents/skills/defiant-gatekeeper-macro-news-analysis/SKILL.md). Its dated Markdown update triggers the website workflow. See the [evidence workflow](docs/evidence-workflow.md) for release timing and known limitations.

For a local capture, run `python main.py run`, `python validate_fresh_macro_data.py` and `bash update_web_data.sh` in order. These commands update local ledgers and reports. Previewing the website needs none of those writes. Run the Python regression suite with `python -m pytest tests` after installing pytest.

## Historical research

[Research → Replay](https://macro-analysis.bronson113.org/#research/replay) contains the [July–December portfolio simulations](web/src/research/advice-replay-2026-12.md) and the [five-video event review](web/src/research/defiant-gatekeeper-event-review-2026-12.md). Both are dated studies. The daily workflow never recalculates past calls using the latest skill.

From a full clone, run `python -m scripts.replay_advice --details` for the original publication decisions, simulated weights and daily excess-return inputs. Run `python scripts/replay_regimes.py --details` for overlapping forward windows by regime. Both run offline against frozen outcomes and Git history. They leave the live ledgers untouched.

## Setup

1. Use Python 3.12 and Node 24 to match the publishing workflow.
2. Install the required dependencies:
   ```bash
   pip install -r requirements.txt
   ```

## Usage

The system exposes a CLI through `main.py` with several sub-commands:

- **Run full daily pipeline** (fetch data, analyze, and generate report):
  ```bash
  python main.py run
  ```

- **Generate markdown reports** (from existing data):
  ```bash
  python main.py report
  ```

- **Generate weekly macro digests** (synthesize daily snapshots into weekly summaries):
  ```bash
  python main.py digest
  # or backfill all historical weeks
  python main.py digest --backfill
  ```

- **View the terminal dashboard**:
  ```bash
  python main.py dashboard
  ```

- **Check system status & logs**:
  ```bash
  python main.py status
  ```

- **Evaluate matured research outcomes** (downloads only the instruments and benchmark required by the prospective signal ledger):
  ```bash
  python main.py evaluate
  ```

- **Schedule execution**:
  ```bash
  python main.py schedule --cron
  # or run as a continuous daemon
  python main.py schedule --daemon
  ```

## Generated Outputs & State

When run, the system generates and maintains local state in the following directories:
- `data/`: the committed `macro_observations.sqlite` database stores compact, per-indicator observation histories; indicators, snapshots, news, run logs, prospective signal assessments, and source-health results remain CSV ledgers. The legacy observation CSV is migrated and removed only after row verification and the 5 MB size check. If the SQLite ledger exceeds 5 MB, the pipeline tries stronger lossless compression before rejecting it; all observations and vintages are retained. `data/macro_data.db` is a separate legacy artifact retained for compatibility.
- `output/`: Generated Markdown reports, raw and unified dashboard JSON, and `outcome_evaluation.json` after `python main.py evaluate` runs.
- `logs/`: System logs and execution audits.
- `cache/`: Local cache to minimize redundant API requests.

## Evidence, Sources, and Evaluation Limits

- `WATCH` marks evidence worth further research; `AVOID` marks adverse evidence requiring review; `NEUTRAL` means the current deterministic evidence does not justify either priority. These are postures, not trade directives.
- Each evidence assessment shows a score range, coverage percentage, supporting and adverse factors, and missing inputs. Missing evidence reduces confidence; it is not treated as a favorable signal.
- FRED, Yahoo Finance, Google News, and other free sources can be delayed, incomplete, rate-limited, or change format. `data/source_health.csv` records the latest fetch outcome per source key; the exported dashboard surfaces those machine-readable states instead of silently treating failed inputs as current.
- Outcome evaluation is a point-in-time research check against recorded sector postures, with a one-way 10 bps cost and no look-ahead pricing. It remains `INSUFFICIENT_SAMPLE` until at least 30 matured observations cover at least 365 elapsed days, so it is not strategy validation or a performance promise.

## Regime interpretation contract

- The four macro situations describe **current levels**, not recent direction:
  policy is classified from the real-policy gap (`> +0.50 pp` restrictive,
  `< -0.50 pp` accommodative) and reserve liquidity from its normalized,
  history-relative percentile (`>= 60th` abundant, `<= 40th` scarce).
- Situation 4 is `RESTRICTIVE + ABUNDANT`; a high liquidity percentile remains
  abundant even when its 30-day momentum is deteriorating. Neutral, stale,
  missing, or materially conflicted core evidence intentionally returns
  Situation 0 rather than forcing a quadrant.
- Report policy and liquidity momentum separately at 30 and 90 days. Report
  New York Fed Survey of Market Expectations policy and Fed balance-sheet
  consensus separately; consensus is forward-looking, optional, and never
  changes the current situation. Survey reference dates identify when questions
  went out, not when answers became public. If an official workbook has no
  results-publication date, it is eligible from the UTC day after it was first
  downloaded. The four existing vintages use the first archived daily report
  showing those values (Aug 16, Aug 21, Oct 9 and Nov 19, 2026), not an exact
  NY Fed publication timestamp. Rate and asset forecasts show their own targets.
- The reserve-liquidity proxy (`Fed assets - TGA - ON RRP`, normalized by
  nominal GDP) is a research heuristic, not broad money or proof of QE. The
  skill and dashboard require freshness, history coverage, units, and
  corroboration checks before treating a quadrant as actionable.
- Sector mappings are conditional research hypotheses. Valuation, credit,
  labor/inflation, source quality, and tax friction can reduce confidence or
  widen the evidence range or leave the posture `NEUTRAL`; they are not
  deterministic forecasts or trade instructions. Public sector outputs are
  `WATCH`, `NEUTRAL`, or `AVOID` with score, range, coverage, factors, and
  missing-evidence fields.

## Architecture

- **`fetcher.py`**: Retrieves data from FRED and Yahoo Finance.
- **`storage.py`**: Manages CSV-backed time-series ledgers and the legacy SQLite compatibility artifact.
- **`analyzer.py`**: Synthesizes the raw data into macro regime categorizations.
- **`reporter.py`**: Formats the analysis into Terminal Dashboards and Markdown reports.
- **`weekly_digest.py`**: Synthesizes daily observations, regime state, and news into institutional weekly macro digests.
- **`scheduler.py`**: Manages daily execution logic.
