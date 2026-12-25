"""
Weekly Macro Digest Generator.
Synthesizes daily snapshots, indicators, news, and sector assessments
into institutional-grade weekly macro digests.
"""

import json
import logging
import math
import os
import re
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from config import (
    NEWS_CSV,
    OBSERVATIONS_DB,
    OUTPUT_DIR,
    SNAPSHOTS_CSV,
)
from observation_sqlite import ObservationSQLiteStore, read_observations

logger = logging.getLogger(__name__)

RESEARCH_DISCLOSURE = (
    "Deterministic outputs are research heuristics, not trade instructions or a "
    "validated strategy. WATCH and AVOID indicate research priority only."
)


def fmt_val(
    val: Optional[float],
    fmt_spec: str = ":,.2f",
    prefix: str = "",
    suffix: str = "",
    default: str = "N/A",
) -> str:
    """Safely format numeric values."""
    if val is None or (isinstance(val, float) and (math.isnan(val) or math.isinf(val))):
        return default
    try:
        format_str = "{" + fmt_spec + "}"
        return prefix + format_str.format(val) + suffix
    except Exception:
        return default


def fmt_delta(
    delta: Optional[float],
    fmt_spec: str = ":+,.2f",
    prefix: str = "",
    suffix: str = "",
    default: str = "N/A",
) -> str:
    """Safely format delta values with explicit sign."""
    if delta is None or (isinstance(delta, float) and (math.isnan(delta) or math.isinf(delta))):
        return default
    try:
        format_str = "{" + fmt_spec + "}"
        return prefix + format_str.format(delta) + suffix
    except Exception:
        return default


def _atomic_write(filepath: Path, content: str) -> None:
    """Safely write text content to a file via atomic replacement."""
    filepath = Path(filepath)
    filepath.parent.mkdir(parents=True, exist_ok=True)
    temp_file = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", dir=filepath.parent, delete=False, encoding="utf-8"
        ) as f:
            temp_file = Path(f.name)
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp_file, filepath)
    finally:
        if temp_file and temp_file.exists():
            try:
                temp_file.unlink()
            except OSError:
                pass


class WeeklyDigestGenerator:
    """Generates weekly macro digest markdown reports and JSON indexes."""

    def __init__(
        self,
        snapshots_path: Path = SNAPSHOTS_CSV,
        observations_path: Path = OBSERVATIONS_DB,
        news_path: Path = NEWS_CSV,
        output_dir: Path = OUTPUT_DIR,
    ):
        self.snapshots_path = Path(snapshots_path)
        self.observations_path = Path(observations_path)
        self.news_path = Path(news_path)
        self.output_dir = Path(output_dir)
        self._snapshots_df: Optional[pd.DataFrame] = None
        self._observations_by_key: Dict[str, pd.DataFrame] = {}
        self._news_df: Optional[pd.DataFrame] = None

    def _load_snapshots(self) -> pd.DataFrame:
        if self._snapshots_df is None:
            if self.snapshots_path.exists():
                try:
                    df = pd.read_csv(self.snapshots_path)
                    df["datetime"] = pd.to_datetime(df["date"], errors="coerce")
                    df = df.dropna(subset=["datetime"]).drop_duplicates("date", keep="last").sort_values("date")
                    df = df[df["datetime"] <= pd.Timestamp.today().normalize()]
                    self._snapshots_df = df
                except Exception as e:
                    logger.error("Failed to load snapshots: %s", e)
                    self._snapshots_df = pd.DataFrame()
            else:
                self._snapshots_df = pd.DataFrame()
        return self._snapshots_df

    def _load_observations(self, key: str) -> pd.DataFrame:
        """Cache fallback series for this digest only, without loading the full ledger."""
        if key not in self._observations_by_key and self.observations_path.exists():
            if self.observations_path.suffix.lower() in {".sqlite", ".sqlite3", ".db"}:
                df = ObservationSQLiteStore(self.observations_path).read_indicator(key)
            else:
                df = read_observations(self.observations_path, keys=[key])
            if not df.empty:
                df["datetime"] = pd.to_datetime(df["date"], errors="coerce")
                df = df.dropna(subset=["datetime", "value"])
            self._observations_by_key[key] = df
        return self._observations_by_key.get(key, pd.DataFrame())

    def _load_news(self) -> pd.DataFrame:
        if self._news_df is None:
            if self.news_path.exists():
                try:
                    df = pd.read_csv(self.news_path)
                    self._news_df = df
                except Exception as e:
                    logger.error("Failed to load news: %s", e)
                    self._news_df = pd.DataFrame()
            else:
                self._news_df = pd.DataFrame()
        return self._news_df

    def get_available_weeks(self, min_date: str = "2026-07-01") -> List[Dict[str, Any]]:
        """Identify distinct trading weeks from snapshots on or after min_date."""
        df = self._load_snapshots()
        if df.empty:
            return []

        filtered = df[df["date"] >= min_date].copy()
        if filtered.empty:
            return []

        # Group by Monday of each calendar week
        filtered["week_start_dt"] = filtered["datetime"].apply(
            lambda dt: dt - timedelta(days=dt.weekday())
        )
        filtered["week_start"] = filtered["week_start_dt"].dt.strftime("%Y-%m-%d")

        weeks = []
        for week_start_str, group in filtered.groupby("week_start"):
            # Prefer business days (Monday-Friday) for trading week bounds
            weekdays_group = group[group["datetime"].dt.weekday < 5]
            target_group = weekdays_group if not weekdays_group.empty else group

            dates = sorted(target_group["date"].unique().tolist())
            if not dates:
                continue
            start_date = dates[0]
            end_date = dates[-1]

            dt_start = datetime.strptime(start_date, "%Y-%m-%d")
            dt_end = datetime.strptime(end_date, "%Y-%m-%d")
            year, week_num, _ = dt_end.isocalendar()
            week_id = f"{year}-W{week_num:02d}"

            if dt_start.month == dt_end.month:
                label = f"{dt_start.strftime('%b %d')} – {dt_end.strftime('%b %d, %Y')}"
            else:
                label = f"{dt_start.strftime('%b %d')} – {dt_end.strftime('%b %d, %Y')}"

            weeks.append({
                "week_id": week_id,
                "start_date": start_date,
                "end_date": end_date,
                "label": label,
                "trading_days": len(dates),
                "dates": dates,
            })

        # Return ordered newest to oldest
        weeks.sort(key=lambda w: w["end_date"], reverse=True)
        return weeks

    def _get_obs_value(self, key: str, date: str) -> Optional[float]:
        """Fetch indicator observation on or nearest before the target date."""
        obs = self._load_observations(key)
        if obs.empty:
            return None
        matches = obs[obs["date"] <= date]
        for field in ("release_date", "publication_date", "vintage_date"):
            if field in matches:
                matches = matches[matches[field].isna() | (matches[field].astype(str).str[:10] <= date)]
        if matches.empty:
            return None
        latest = matches.sort_values("date", kind="stable").iloc[-1]
        if (pd.Timestamp(date) - latest["datetime"]).days > 7:
            return None
        try:
            return float(latest["value"])
        except (ValueError, TypeError):
            return None

    def compute_weekly_deltas(self, start_date: str, end_date: str) -> Dict[str, Any]:
        """Compute start-of-week vs end-of-week values and deltas for core metrics."""
        df = self._load_snapshots()
        if df.empty:
            return {}

        start_rows = df[df["date"] == start_date]
        end_rows = df[df["date"] == end_date]

        if start_rows.empty or end_rows.empty:
            return {}

        start = start_rows.iloc[0].to_dict()
        end = end_rows.iloc[0].to_dict()

        def get_val(field: str, obs_key: Optional[str] = None) -> Tuple[Optional[float], Optional[float]]:
            s_val = start.get(field)
            e_val = end.get(field)

            if (s_val is None or pd.isna(s_val)) and obs_key:
                s_val = self._get_obs_value(obs_key, start_date)
            if (e_val is None or pd.isna(e_val)) and obs_key:
                e_val = self._get_obs_value(obs_key, end_date)

            try:
                s_float = float(s_val) if s_val is not None and not pd.isna(s_val) else None
            except (ValueError, TypeError):
                s_float = None

            try:
                e_float = float(e_val) if e_val is not None and not pd.isna(e_val) else None
            except (ValueError, TypeError):
                e_float = None

            return s_float, e_float

        def diff(s: Optional[float], e: Optional[float]) -> Optional[float]:
            if start_date != end_date and s is not None and e is not None:
                return e - s
            return None

        def pct_diff(s: Optional[float], e: Optional[float]) -> Optional[float]:
            if start_date != end_date and s is not None and e is not None and s != 0:
                return 100.0 * (e - s) / s
            return None

        # 1. Liquidity
        net_liq_s, net_liq_e = get_val("net_liquidity")
        fed_assets_s, fed_assets_e = get_val("fed_assets")
        tga_s, tga_e = get_val("tga")
        rrp_s, rrp_e = get_val("rrp")

        # Older snapshots recorded both WALCL and TGA in millions.
        if fed_assets_s and fed_assets_s > 100_000:
            fed_assets_s /= 1000
            if tga_s is not None:
                tga_s /= 1000
        if fed_assets_e and fed_assets_e > 100_000:
            fed_assets_e /= 1000
            if tga_e is not None:
                tga_e /= 1000

        norm_liq_s, norm_liq_e = get_val("normalized_liquidity_pct_gdp")
        liq_pctile_s, liq_pctile_e = get_val("liquidity_percentile")

        # 2. Rates & Yield Curve
        dff_s, dff_e = get_val("policy_rate", "dff")
        t10_s, t10_e = get_val("treasury_10y", "treasury_10y")
        t2_s, t2_e = get_val("treasury_2y", "treasury_2y")
        s10_2_s, s10_2_e = get_val("spread_10y_2y", "spread_10y_2y")
        real_yield_s, real_yield_e = get_val("real_yield_10y")

        # 3. Credit
        hy_oas_s, hy_oas_e = get_val("high_yield_oas", "high_yield_oas")
        ig_oas_s, ig_oas_e = get_val("invest_grade_oas", "invest_grade_oas")
        nfci_s, nfci_e = get_val("chicago_fed_nfci", "chicago_fed_nfci")

        # 4. Equities, Volatility & Commodities
        sp500_s, sp500_e = get_val("sp500")
        vix_s, vix_e = get_val("vix")
        dxy_s, dxy_e = get_val("dxy")
        crude_s, crude_e = get_val("crude_oil", "crude_oil")
        gold_s, gold_e = get_val("gold", "gold")
        copper_s, copper_e = get_val("copper", "copper")
        fear_greed_s, fear_greed_e = get_val("cnn_fear_greed_index")

        return {
            "liquidity": {
                "net_liquidity": {"start": net_liq_s, "end": net_liq_e, "delta": diff(net_liq_s, net_liq_e), "pct": pct_diff(net_liq_s, net_liq_e)},
                "fed_assets": {"start": fed_assets_s, "end": fed_assets_e, "delta": diff(fed_assets_s, fed_assets_e)},
                "tga": {"start": tga_s, "end": tga_e, "delta": diff(tga_s, tga_e)},
                "rrp": {"start": rrp_s, "end": rrp_e, "delta": diff(rrp_s, rrp_e)},
                "normalized_pct_gdp": {"start": norm_liq_s, "end": norm_liq_e, "delta": diff(norm_liq_s, norm_liq_e)},
                "percentile": {"start": liq_pctile_s, "end": liq_pctile_e, "delta": diff(liq_pctile_s, liq_pctile_e)},
            },
            "rates": {
                "policy_rate": {"start": dff_s, "end": dff_e, "delta_bps": diff(dff_s, dff_e) * 100 if diff(dff_s, dff_e) is not None else None},
                "treasury_10y": {"start": t10_s, "end": t10_e, "delta_bps": diff(t10_s, t10_e) * 100 if diff(t10_s, t10_e) is not None else None},
                "treasury_2y": {"start": t2_s, "end": t2_e, "delta_bps": diff(t2_s, t2_e) * 100 if diff(t2_s, t2_e) is not None else None},
                "spread_10y_2y": {"start": s10_2_s, "end": s10_2_e, "delta_bps": diff(s10_2_s, s10_2_e) * 100 if diff(s10_2_s, s10_2_e) is not None else None},
                "real_yield_10y": {"start": real_yield_s, "end": real_yield_e, "delta_bps": diff(real_yield_s, real_yield_e) * 100 if diff(real_yield_s, real_yield_e) is not None else None},
            },
            "credit": {
                "high_yield_oas": {"start": hy_oas_s, "end": hy_oas_e, "delta_bps": diff(hy_oas_s, hy_oas_e) * 100 if diff(hy_oas_s, hy_oas_e) is not None else None},
                "invest_grade_oas": {"start": ig_oas_s, "end": ig_oas_e, "delta_bps": diff(ig_oas_s, ig_oas_e) * 100 if diff(ig_oas_s, ig_oas_e) is not None else None},
                "chicago_fed_nfci": {"start": nfci_s, "end": nfci_e, "delta": diff(nfci_s, nfci_e)},
            },
            "market": {
                "sp500": {"start": sp500_s, "end": sp500_e, "delta": diff(sp500_s, sp500_e), "pct": pct_diff(sp500_s, sp500_e)},
                "vix": {"start": vix_s, "end": vix_e, "delta": diff(vix_s, vix_e)},
                "dxy": {"start": dxy_s, "end": dxy_e, "delta": diff(dxy_s, dxy_e), "pct": pct_diff(dxy_s, dxy_e)},
                "crude_oil": {"start": crude_s, "end": crude_e, "delta": diff(crude_s, crude_e), "pct": pct_diff(crude_s, crude_e)},
                "gold": {"start": gold_s, "end": gold_e, "delta": diff(gold_s, gold_e), "pct": pct_diff(gold_s, gold_e)},
                "copper": {"start": copper_s, "end": copper_e, "delta": diff(copper_s, copper_e), "pct": pct_diff(copper_s, copper_e)},
                "fear_greed": {"start": fear_greed_s, "end": fear_greed_e, "delta": diff(fear_greed_s, fear_greed_e)},
            },
        }

    def get_weekly_regime_trajectory(self, start_date: str, end_date: str) -> Dict[str, Any]:
        """Track macro situation and regime changes during the week."""
        df = self._load_snapshots()
        week_snaps = df[(df["date"] >= start_date) & (df["date"] <= end_date)].sort_values("date")

        def axis(row, field):
            value = row.get(field)
            return str(value).strip() if pd.notna(value) and str(value).strip() else "UNAVAILABLE"

        def situation(row):
            value = pd.to_numeric(row.get("situation_id"), errors="coerce")
            if pd.isna(value) or value not in range(5):
                return None
            expected = {
                1: ("ACCOMMODATIVE", "ABUNDANT"), 2: ("ACCOMMODATIVE", "SCARCE"),
                3: ("RESTRICTIVE", "SCARCE"), 4: ("RESTRICTIVE", "ABUNDANT"),
            }
            levels = axis(row, "policy_state"), axis(row, "liquidity_state")
            if value and levels != expected[value]:
                return None
            return int(value)

        def label(value):
            if value is None:
                return "UNAVAILABLE"
            return f"Situation {value}" if value else "Situation 0 · No actionable macro quadrant"

        records = week_snaps.to_dict("records")
        first, last = (records[0], records[-1]) if records else ({}, {})
        trajectory = [situation(row) for row in records]
        stable = None
        if len(records) >= 2 and None not in trajectory:
            stable = len(set(trajectory)) == 1
        return {
            "start_situation_id": situation(first),
            "end_situation_id": situation(last),
            "start_situation_label": label(situation(first)),
            "end_situation_label": label(situation(last)),
            "is_stable": stable,
            "trajectory": [
                f"{row['date']} · {value if value is not None else 'UNAVAILABLE'}"
                for row, value in zip(records, trajectory)
            ],
            "start_policy": axis(first, "policy_state"),
            "end_policy": axis(last, "policy_state"),
            "start_liquidity": axis(first, "liquidity_state"),
            "end_liquidity": axis(last, "liquidity_state"),
        }

    def get_weekly_news_digest(self, start_date: str, end_date: str, limit: int = 8) -> List[Dict[str, str]]:
        """Retrieve and summarize top news events published during the week."""
        news_df = self._load_news()
        if news_df.empty:
            return []

        filtered = news_df[
            (news_df["date"] >= start_date) & (news_df["date"] <= end_date)
        ].copy()
        for field in ("published_at", "retrieved_at"):
            if field in filtered:
                filtered = filtered[filtered[field].isna() | (filtered[field].astype(str).str[:10] <= end_date)]

        if filtered.empty:
            return []

        filtered = filtered.sort_values(by="date", ascending=False, kind="stable")

        seen_titles = set()
        unique_news = []
        for _, row in filtered.iterrows():
            title = str(row.get("title") or "").strip()
            title_key = re.sub(r"[^a-zA-Z0-9]", "", title[:40].lower())
            if not title_key or title_key in seen_titles:
                continue
            seen_titles.add(title_key)
            unique_news.append({
                "date": str(row.get("date") or ""),
                "title": title,
                "summary": str(row.get("summary") or ""),
                "category": str(row.get("category") or "Macro"),
                "source": str(row.get("source") or "News"),
                "link": str(row.get("link") or ""),
            })
            if len(unique_news) >= limit:
                break

        return unique_news

    def _decision_sections(self, end_date, regime, rates, liq):
        # Reuse the validated five sections only from the corresponding daily
        # artifact. Older snapshots lack per-metric horizons and release dates.
        path = self.output_dir / f"macro_report_{end_date}.md"
        if path.exists():
            report = path.read_text(encoding="utf-8")
            sections = report.partition("## Current State\n")[2].partition("## Notable Summary\n")[0]
            if (report.startswith(f"# Daily Macro Evidence Report ({end_date})")
                    and re.findall(r"^## (.+)$", sections, re.M) == [
                        "Momentum", "Market Consensus", "Interpretation", "Data Quality"
                    ]):
                return "## Current State\n" + sections.strip()

        row = self._load_snapshots().loc[lambda df: df["date"] == end_date].iloc[-1].to_dict()

        def overlay(axis, horizon):
            key = f"{axis}_momentum_{horizon}d"
            value = row.get(key + "_value")
            if pd.isna(row.get(key)) or pd.isna(value):
                return "UNAVAILABLE"
            return f"{row[key]} ({fmt_delta(value, ':+.3f', suffix=' pp')})"

        return f"""## Current State

**{regime['end_situation_label']}** · Policy {regime['end_policy']} · Reserve liquidity {regime['end_liquidity']}

Nominal policy rate (DFF) {fmt_val(rates['policy_rate']['end'], ':.3f', suffix='%')}. The policy gap is {fmt_val(row.get('policy_gap'), ':+.3f', suffix=' pp')}. A neutral gap falls within ±0.50 percentage points. Neutrality alone says little about the nominal rate.

Aligned liquidity {fmt_val(liq['normalized_pct_gdp']['end'], ':.3f', suffix='% of GDP')} · percentile {fmt_val(liq['percentile']['end'], ':.1f')}. Historical thresholds as a share of GDP are P40 {fmt_val(row.get('liquidity_historical_p40'), ':.3f', suffix='%')}, median {fmt_val(row.get('liquidity_historical_median'), ':.3f', suffix='%')} and P60 {fmt_val(row.get('liquidity_historical_p60'), ':.3f', suffix='%')}.

## Momentum

| Measure | 30 days | 90 days |
| :--- | :--- | :--- |
| Policy gap | {overlay('policy', 30)} | {overlay('policy', 90)} |
| Reserve liquidity / GDP | {overlay('liquidity', 30)} | {overlay('liquidity', 90)} |

## Market Consensus

Policy and Fed balance-sheet consensus are UNAVAILABLE. This snapshot lacks verified survey horizons for each metric.

## Interpretation

The two current levels determine the quadrant. Compare funding pressure, credit spreads and labor conditions before drawing sector conclusions.

## Data Quality

Quadrant quality {row.get('quadrant_quality') if pd.notna(row.get('quadrant_quality')) else 'UNAVAILABLE'}. The full daily observation dates and funding checks are unavailable for this archive."""

    def generate_weekly_digest_markdown(self, week_info: Dict[str, Any]) -> str:
        start, end = week_info["start_date"], week_info["end_date"]
        deltas = self.compute_weekly_deltas(start, end)
        regime = self.get_weekly_regime_trajectory(start, end)
        decisions = self._decision_sections(end, regime, deltas["rates"], deltas["liquidity"])
        stability = {
            True: "The quadrant was unchanged across captured dates.",
            False: "The quadrant changed during the week.",
            None: "Too few classified dates to assess stability.",
        }[regime["is_stable"]]

        def row(label, group, key, suffix="", delta="delta", prefix=""):
            item = deltas[group][key]
            unit = {"delta_bps": " bp", "pct": "%"}.get(delta, suffix)
            change = fmt_delta(item[delta], suffix=unit, prefix=prefix if delta == "delta" else "")
            left = fmt_val(item["start"], prefix=prefix, suffix=suffix)
            right = fmt_val(item["end"], prefix=prefix, suffix=suffix)
            return f"| {label} | {left} | {right} | {change} |"

        rows = [
            row("Reserve Liquidity Proxy", "liquidity", "net_liquidity", "B", prefix="$"),
            row("Fed assets", "liquidity", "fed_assets", "B", prefix="$"),
            row("Treasury General Account", "liquidity", "tga", "B", prefix="$"),
            row("Overnight reverse repos", "liquidity", "rrp", "B", prefix="$"),
            row("10Y Treasury yield", "rates", "treasury_10y", "%", "delta_bps"),
            row("2Y Treasury yield", "rates", "treasury_2y", "%", "delta_bps"),
            row("10Y − 2Y spread", "rates", "spread_10y_2y", " pp", "delta_bps"),
            row("10Y real yield proxy", "rates", "real_yield_10y", "%", "delta_bps"),
            row("High yield OAS", "credit", "high_yield_oas", "%", "delta_bps"),
            row("AAA US corporate OAS", "credit", "invest_grade_oas", "%", "delta_bps"),
            row("Chicago Fed ANFCI", "credit", "chicago_fed_nfci"),
            row("S&P 500", "market", "sp500", delta="pct"),
            row("VIX", "market", "vix"),
            row("US Dollar Index", "market", "dxy", delta="pct"),
            row("WTI crude", "market", "crude_oil", delta="pct", prefix="$"),
            row("Gold", "market", "gold", delta="pct", prefix="$"),
            row("Copper", "market", "copper", delta="pct", prefix="$"),
            row("CNN Fear & Greed", "market", "fear_greed"),
        ]
        table = "\n".join(rows)
        news = self.get_weekly_news_digest(start, end)
        headlines = "\n".join(
            f"- {event['date']} · {event['source']} · {event['title']}" for event in news
        ) or "No headlines available."

        return f"""# Weekly Macro Digest ({week_info['label']})

*Defiant Gatekeeper · {week_info['trading_days']} captured dates through {end}*

> {RESEARCH_DISCLOSURE}

{decisions}

## 1. Active Macro Situation (Weekly Review)

{stability}

**Situation by date** · {' → '.join(regime['trajectory'])}

## 2. Weekly Indicator Movements

Changes compare the first and last captured readings. A single observation cannot establish a change. Shiller P/E is omitted because historical snapshots cannot confirm its freshness.

| Indicator | {start} | {end} | Change |
| :--- | ---: | ---: | ---: |
{table}

## 3. Reserve Liquidity Proxy Flow

The dollar proxy subtracts the Treasury account and overnight reverse repos from Fed assets. A decrease in either liability raises the proxy, all else equal. Daily inputs can have different observation dates. The aligned weekly share of GDP determines the liquidity level.

## 4. Key Catalysts and Headlines

These headlines provide context only.

{headlines}

## 5. Forward Outlook

Recheck the policy gap and the rolling liquidity thresholds as releases arrive. Liquidity is scarce at or below P40 and abundant at or above P60. Momentum and survey expectations leave these classifications unchanged. Compare funding spreads with credit and earnings evidence to assess risk.
"""

    def build_weekly_digest(self, week_info: Dict[str, Any]) -> str:
        """Generate and save markdown for a single week."""
        end_date = week_info["end_date"]
        content = self.generate_weekly_digest_markdown(week_info)
        out_file = self.output_dir / f"weekly_digest_{end_date}.md"
        _atomic_write(out_file, content)
        logger.info("Saved weekly digest for %s to %s", week_info["week_id"], out_file)
        return str(out_file)

    def build_all_weekly_digests(
        self, min_date: str = "2026-07-01", *, latest_only: bool = False
    ) -> List[Dict[str, Any]]:
        """Backfill and generate weekly digests for all available weeks."""
        weeks = self.get_available_weeks(min_date=min_date)
        if not weeks:
            logger.warning("No weeks found for weekly digests.")
            return []

        index_entries = []
        for week in (weeks[:1] if latest_only else weeks):
            try:
                self.build_weekly_digest(week)
                deltas = self.compute_weekly_deltas(week["start_date"], week["end_date"])
                regime = self.get_weekly_regime_trajectory(week["start_date"], week["end_date"])

                liq = deltas.get("liquidity", {})
                rates = deltas.get("rates", {})
                credit = deltas.get("credit", {})
                market = deltas.get("market", {})

                net_liq_delta = liq.get("net_liquidity", {}).get("delta")
                sp500_pct = market.get("sp500", {}).get("pct")
                t10_delta_bps = rates.get("treasury_10y", {}).get("delta_bps")
                hy_oas_delta_bps = credit.get("high_yield_oas", {}).get("delta_bps")

                index_entries.append({
                    "week_id": week["week_id"],
                    "date": week["end_date"],
                    "start_date": week["start_date"],
                    "end_date": week["end_date"],
                    "label": week["label"],
                    "trading_days": week["trading_days"],
                    "path": f"digests/weekly_digest_{week['end_date']}.md",
                    "filename": f"weekly_digest_{week['end_date']}.md",
                    "situation_id": regime.get("end_situation_id"),
                    "situation_label": regime.get("end_situation_label"),
                    "net_liquidity_change": fmt_delta(net_liq_delta, ":+,.2f", prefix="$", suffix=" B"),
                    "sp500_change": fmt_delta(sp500_pct, ":+.2f", suffix="%"),
                    "treasury_10y_change": fmt_delta(t10_delta_bps, ":+.1f", suffix=" bps"),
                    "hy_oas_change": fmt_delta(hy_oas_delta_bps, ":+.1f", suffix=" bps"),
                })
            except Exception as e:
                raise RuntimeError(f"Could not generate digest for {week['week_id']}") from e

        index_path = self.output_dir / "weekly_digests_index.json"
        merged = {}
        if index_path.exists():
            previous = json.loads(index_path.read_text(encoding="utf-8"))
            merged = {entry["date"]: entry for entry in previous}
        merged.update({entry["date"]: entry for entry in index_entries})
        ordered = [merged[day] for day in sorted(merged, reverse=True)]
        latest = self.output_dir / f"weekly_digest_{ordered[0]['date']}.md"
        _atomic_write(self.output_dir / "latest_weekly_digest.md", latest.read_text(encoding="utf-8"))
        _atomic_write(index_path, json.dumps(ordered, indent=2) + "\n")
        return index_entries


def run_weekly_digest(backfill: bool = False, min_date: str = "2026-07-01") -> List[Dict[str, Any]]:
    """CLI / programmatic helper to run weekly digest generation."""
    generator = WeeklyDigestGenerator()
    return generator.build_all_weekly_digests(min_date=min_date, latest_only=not backfill)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Generate Weekly Macro Digests")
    parser.add_argument("--backfill", action="store_true", help="Backfill all historical weeks")
    parser.add_argument("--min-date", default="2026-07-01", help="Earliest date to include")
    args = parser.parse_args()

    results = run_weekly_digest(backfill=args.backfill, min_date=args.min_date)
    print(f"Generated {len(results)} weekly macro digests.")
